"""
services/api/main.py — FastAPI API Gateway for BankRAG v4
Single external entry point. Invokes the LangGraph agent.
"""
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from shared.config.settings import get_settings
from shared.models.schemas import (
    ChatRequest, ChatResponse, SourceCitation,
    IngestResponse, HealthResponse
)
from agents.graph_agent import run_agent, get_agent
from shared.utils.vector_store import collection_count
from graph.neo4j.client import is_connected, node_count
from shared.utils.logging_utils import setup_logger

logger = setup_logger("api")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("BankRAG v4 API starting — warming up agent...")
    get_agent()
    logger.info("Agent ready.")
    yield
    logger.info("API shutdown.")


app = FastAPI(
    title="BankRAG v4 — Agentic RAG API",
    version="4.0.0",
    description="LangGraph-orchestrated RAG with Neo4j knowledge graph",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])


@app.post("/api/chat", response_model=ChatResponse, tags=["Agent"])
async def chat(request: ChatRequest):
    """
    Run the full LangGraph agentic RAG pipeline:
    query_router → vector+graph retrieval → context_merger → LLM → guardrail
    """
    t0 = time.perf_counter()
    try:
        state = await run_agent(
            question=request.question,
            session_id=request.session_id,
            use_graph=request.use_graph,
        )
    except Exception as e:
        logger.exception("Agent error")
        raise HTTPException(status_code=500, detail=str(e))

    wall_ms = round((time.perf_counter() - t0) * 1000, 1)

    sources = []
    for chunk in state.get("vector_results", [])[:5]:
        sources.append(SourceCitation(
            source_type="vector",
            content=chunk.content[:200],
            source=chunk.source,
            score=chunk.score,
        ))
    for gr in state.get("graph_results", [])[:3]:
        sources.append(SourceCitation(
            source_type="graph",
            content=str(gr.properties)[:200],
            entity=gr.entity,
        ))

    latency = {**state.get("latency_ms", {}), "wall_ms": wall_ms}

    return ChatResponse(
        answer=state.get("final_answer", "No answer generated."),
        sources=sources,
        intent=state.get("intent"),
        entities=state.get("entities", []),
        pii_redacted=state.get("pii_redacted", 0),
        tool_calls=state.get("tool_calls", []),
        session_id=request.session_id,
        latency_ms=latency,
    )


@app.post("/api/ingest/directory", response_model=IngestResponse, tags=["Ingestion"])
async def ingest_directory():
    """CDC-aware ingestion of all PDFs in data/pdfs/ into ChromaDB + Neo4j."""
    from services.ingestion.pipeline import run_ingestion
    result = await run_ingestion(settings.data_pdf_dir)
    return result


@app.get("/health", tags=["System"])
async def health():
    neo4j_ok = is_connected()
    return {
        "status": "ok",
        "vector_chunks": collection_count(),
        "neo4j_connected": neo4j_ok,
        "neo4j_nodes": node_count() if neo4j_ok else {},
        "embedding_model": settings.embedding_model,
        "llm_model": settings.ollama_model,
    }


@app.get("/", tags=["System"])
async def root():
    return {"message": "BankRAG v4 Agentic RAG API", "docs": "/docs"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("services.api.main:app", host="0.0.0.0", port=8000, reload=True)
