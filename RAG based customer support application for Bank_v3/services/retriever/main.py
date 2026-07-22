"""
services/retriever/main.py
Retriever Service — FastAPI microservice (port 8001)

Responsibilities:
  - Embed the incoming query using the local HuggingFace model
  - Search ChromaDB for top-K semantically similar chunks
  - Apply a similarity score threshold
  - Log all retrieved chunks (chunk_id, source, score, snippet) to JSONL
  - Return structured ChunkResult list

Endpoint:
  POST /retrieve
  GET  /health
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from shared.config.settings import get_settings
from shared.models.schemas import RetrieveRequest, RetrieveResponse, ChunkResult, HealthResponse
from shared.utils.logging_utils import setup_logger, ChunkLogger
from shared.utils.vector_store import similarity_search_with_score, collection_count

logger = setup_logger("retriever_service")
settings = get_settings()

# Setup chunk logger
chunk_logger = ChunkLogger(settings.chunk_log_file)


# ── LangSmith tracing setup ────────────────────────────────────────────────────
if settings.langchain_tracing_v2 and settings.langchain_api_key:
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = settings.langchain_api_key
    os.environ["LANGCHAIN_PROJECT"] = settings.langchain_project
    os.environ["LANGCHAIN_ENDPOINT"] = settings.langchain_endpoint
    logger.info(f"LangSmith tracing enabled → project: {settings.langchain_project}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Retriever Service starting | embedding: {settings.embedding_model}")
    # Warm up embedding model
    from shared.utils.vector_store import get_store
    get_store()
    logger.info(f"Vector store ready. Chunks in store: {collection_count()}")
    yield
    logger.info("Retriever Service shutting down.")


app = FastAPI(
    title="BankRAG — Retriever Service",
    version="2.0.0",
    lifespan=lifespan,
)


@app.post("/retrieve", response_model=RetrieveResponse, tags=["Retrieval"])
async def retrieve(request: RetrieveRequest):
    """
    Semantic retrieval of relevant knowledge-base chunks for a query.

    - Embeds query with local BAAI/bge model (free)
    - Searches ChromaDB with cosine similarity
    - Filters by score threshold
    - Logs retrieved chunks for observability
    """
    if collection_count() == 0:
        raise HTTPException(
            status_code=503,
            detail="Vector store is empty. Run the ingestion service first.",
        )

    t0 = time.perf_counter()
    top_k = request.top_k or settings.top_k_retrieval

    try:
        raw_results = similarity_search_with_score(
            query=request.query,
            k=top_k,
            score_threshold=settings.retrieval_score_threshold,
        )
    except Exception as e:
        logger.exception("ChromaDB search failed")
        raise HTTPException(status_code=500, detail=str(e))

    chunks = []
    for doc, score in raw_results:
        meta = doc.metadata
        chunks.append(
            ChunkResult(
                chunk_id=meta.get("chunk_id", ""),
                content=doc.page_content,
                source=meta.get("source", "unknown"),
                page=meta.get("page"),
                chunk_type=meta.get("chunk_type", "paragraph"),
                section_heading=meta.get("section_heading", ""),
                score=round(float(score), 4),
                metadata=meta,
            )
        )

    elapsed_ms = (time.perf_counter() - t0) * 1000

    # ── Log chunks ────────────────────────────────────────────────────────────
    if settings.log_retrieved_chunks and chunks:
        chunk_logger.log(
            query=request.query,
            chunks=chunks,
            session_id=request.session_id,
        )

    logger.info(
        f"Retrieved {len(chunks)}/{top_k} chunks in {elapsed_ms:.1f}ms "
        f"| query: {request.query[:60]!r}"
    )

    return RetrieveResponse(
        query=request.query,
        chunks=chunks,
        retrieval_ms=round(elapsed_ms, 2),
    )


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    return HealthResponse(
        service="retriever",
        status="ok",
        details={
            "embedding_model": settings.embedding_model,
            "chunks_in_store": collection_count(),
            "top_k": settings.top_k_retrieval,
            "score_threshold": settings.retrieval_score_threshold,
            "langsmith_enabled": settings.langchain_tracing_v2,
        },
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("services.retriever.main:app", host="0.0.0.0", port=8001, reload=True)
