"""
services/gateway/main.py
API Gateway — FastAPI microservice (port 8000)

The single entry-point the frontend (and any external client) talks to.
Orchestrates the full RAG pipeline:

  1. Validate & accept ChatRequest
  2. POST /retrieve  → Retriever Service (port 8001)
  3. POST /generate  → Generator Service (port 8002)
  4. POST /guardrail/sanitise → Guardrail Service (port 8003)
  5. Return ChatResponse with answer + sources + PII count

All service-to-service calls are async (httpx.AsyncClient).
Timeouts and error messages are surfaced cleanly to the caller.
"""
import sys
import time
from pathlib import Path
from contextlib import asynccontextmanager

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from shared.config.settings import get_settings
from shared.models.schemas import (
    ChatRequest, ChatResponse,
    RetrieveRequest, GenerateRequest, GuardrailRequest,
    HealthResponse,
)
from shared.utils.logging_utils import setup_logger

logger = setup_logger("gateway")
settings = get_settings()

TIMEOUT = httpx.Timeout(60.0, connect=5.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("API Gateway starting …")
    yield
    logger.info("API Gateway shutting down.")


app = FastAPI(
    title="BankRAG — API Gateway",
    version="2.0.0",
    description=(
        "RAG-based customer support for retail banking loan products. "
        "Orchestrates Retriever → Generator → Guardrail pipeline."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Helper: call a downstream service ────────────────────────────────────────

async def _post(client: httpx.AsyncClient, url: str, payload: dict) -> dict:
    try:
        resp = await client.post(url, json=payload, timeout=TIMEOUT)
        resp.raise_for_status()
        return resp.json()
    except httpx.ConnectError:
        raise HTTPException(503, f"Service unreachable: {url}")
    except httpx.HTTPStatusError as e:
        raise HTTPException(e.response.status_code, e.response.text)
    except Exception as e:
        raise HTTPException(500, str(e))


# ── Main chat endpoint ─────────────────────────────────────────────────────────

@app.post("/api/chat", response_model=ChatResponse, tags=["Chat"])
async def chat(request: ChatRequest):
    """
    Full RAG pipeline in one call:
      retrieve → generate → guardrail → respond
    """
    timings: dict[str, float] = {}
    async with httpx.AsyncClient() as client:

        # ── Step 1: Retrieve ──────────────────────────────────────────────────
        t0 = time.perf_counter()
        retrieve_payload = RetrieveRequest(
            query=request.question,
            top_k=request.top_k,
            session_id=request.session_id,
        ).model_dump()

        retrieve_data = await _post(
            client,
            f"{settings.retriever_url}/retrieve",
            retrieve_payload,
        )
        timings["retrieval_ms"] = round((time.perf_counter() - t0) * 1000, 1)

        chunks = retrieve_data.get("chunks", [])

        # ── Step 2: Generate ──────────────────────────────────────────────────
        t1 = time.perf_counter()

        # Rebuild ChunkResult objects for generator
        from shared.models.schemas import ChunkResult
        chunk_objects = [ChunkResult(**c) for c in chunks]

        generate_payload = GenerateRequest(
            query=request.question,
            chunks=chunk_objects,
            session_id=request.session_id,
        ).model_dump()

        generate_data = await _post(
            client,
            f"{settings.generator_url}/generate",
            generate_payload,
        )
        timings["generation_ms"] = round((time.perf_counter() - t1) * 1000, 1)
        raw_answer = generate_data.get("raw_answer", "")

        # ── Step 3: Guardrail ─────────────────────────────────────────────────
        t2 = time.perf_counter()
        guardrail_payload = GuardrailRequest(
            text=raw_answer,
            session_id=request.session_id,
        ).model_dump()

        guardrail_data = await _post(
            client,
            f"{settings.guardrail_url}/guardrail/sanitise",
            guardrail_payload,
        )
        timings["guardrail_ms"] = round((time.perf_counter() - t2) * 1000, 1)

        final_answer = guardrail_data.get("sanitised_text", raw_answer)
        pii_count = guardrail_data.get("pii_count", 0)

    if pii_count > 0:
        logger.warning(f"PII redacted from answer: {pii_count} item(s)")

    logger.info(
        f"Chat complete | timings={timings} | "
        f"chunks={len(chunks)} | pii={pii_count}"
    )

    return ChatResponse(
        answer=final_answer,
        sources=chunk_objects,
        pii_redacted=pii_count,
        session_id=request.session_id,
        latency_ms=timings,
    )


# ── Health aggregator ──────────────────────────────────────────────────────────

@app.get("/health", tags=["System"])
async def health():
    """Check health of gateway + all downstream services."""
    statuses = {}
    async with httpx.AsyncClient() as client:
        for svc, url in [
            ("retriever", f"{settings.retriever_url}/health"),
            ("generator", f"{settings.generator_url}/health"),
            ("guardrail", f"{settings.guardrail_url}/health"),
            ("ingestion", f"{settings.ingestion_url}/health"),
        ]:
            try:
                r = await client.get(url, timeout=3.0)
                statuses[svc] = r.json()
            except Exception as e:
                statuses[svc] = {"status": "unreachable", "error": str(e)}

    overall = "ok" if all(
        v.get("status") == "ok" for v in statuses.values()
    ) else "degraded"

    return {"gateway_status": overall, "services": statuses}


@app.get("/", tags=["System"])
async def root():
    return {
        "message": "BankRAG v2 API Gateway",
        "docs": "/docs",
        "health": "/health",
        "chat": "POST /api/chat",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("services.gateway.main:app", host="0.0.0.0", port=8000, reload=True)
