"""
services/generator/main.py
Generator Service — FastAPI microservice (port 8002)

Responsibilities:
  - Accept query + retrieved chunks (from Retriever Service)
  - Build a banking-domain prompt
  - Call the FREE local Ollama LLM (Mistral / LLaMA3 / Phi3 etc.)
  - Return raw answer (before PII guardrail)
  - Traced via LangSmith when enabled

Endpoint:
  POST /generate
  GET  /health

Prerequisites:
  Install Ollama: https://ollama.ai
  Pull a model:  ollama pull mistral
  Run server:    ollama serve   (starts on localhost:11434)
"""
import sys
import time
import os
from pathlib import Path
from contextlib import asynccontextmanager

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi import FastAPI, HTTPException
from langchain_community.chat_models import ChatOllama
from langchain.prompts import PromptTemplate
from langchain.callbacks.tracers import LangChainTracer
from langchain.callbacks.manager import CallbackManager

from shared.config.settings import get_settings
from shared.models.schemas import GenerateRequest, GenerateResponse, HealthResponse
from shared.utils.logging_utils import setup_logger

logger = setup_logger("generator_service")
settings = get_settings()

# ── LangSmith tracing ─────────────────────────────────────────────────────────
_callbacks = []
if settings.langchain_tracing_v2 and settings.langchain_api_key:
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = settings.langchain_api_key
    os.environ["LANGCHAIN_PROJECT"] = settings.langchain_project
    os.environ["LANGCHAIN_ENDPOINT"] = settings.langchain_endpoint
    _callbacks = [LangChainTracer(project_name=settings.langchain_project)]
    logger.info(f"LangSmith tracing enabled → {settings.langchain_project}")


# ── Banking prompt ─────────────────────────────────────────────────────────────
BANKING_PROMPT = PromptTemplate(
    input_variables=["context", "question"],
    template="""You are a knowledgeable and empathetic customer support specialist \
for a retail bank, expert in home loans, personal loans, car loans, education loans, \
and loan against property.

RULES:
- Answer ONLY from the CONTEXT below.
- If the answer is not in the context, say exactly:
  "I don't have that information in our knowledge base. Please contact our branch or helpline."
- Never invent interest rates, percentages, or policy terms.
- Be concise, professional, and friendly.
- If the context contains a table relevant to the question, reference its data directly.
- Do not mention that you are reading from a document.

─────────────────────── CONTEXT ───────────────────────
{context}
────────────────────────────────────────────────────────

Customer Question: {question}

Answer:""",
)


def _build_context(chunks) -> str:
    """Assemble context string from retrieved chunks with type annotations."""
    parts = []
    for i, chunk in enumerate(chunks, 1):
        prefix = f"[{chunk.chunk_type.upper()} from {chunk.source}"
        if chunk.section_heading:
            prefix += f" § {chunk.section_heading}"
        if chunk.page:
            prefix += f", page {chunk.page}"
        prefix += "]"
        parts.append(f"{prefix}\n{chunk.content}")
    return "\n\n---\n\n".join(parts)


def _get_llm():
    """Return ChatOllama instance (free local LLM)."""
    callback_manager = CallbackManager(_callbacks) if _callbacks else None
    kwargs = dict(
        model=settings.ollama_model,
        base_url=settings.ollama_base_url,
        temperature=settings.llm_temperature,
        num_predict=settings.llm_max_tokens,
    )
    if callback_manager:
        kwargs["callback_manager"] = callback_manager
    return ChatOllama(**kwargs)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(
        f"Generator Service starting | model: {settings.ollama_model} "
        f"@ {settings.ollama_base_url}"
    )
    yield
    logger.info("Generator Service shutting down.")


app = FastAPI(
    title="BankRAG — Generator Service",
    version="2.0.0",
    lifespan=lifespan,
)


@app.post("/generate", response_model=GenerateResponse, tags=["Generation"])
async def generate(request: GenerateRequest):
    """
    Generate a grounded answer from query + retrieved context chunks.
    Uses a free local Ollama LLM (no API key required).
    """
    if not request.chunks:
        return GenerateResponse(
            raw_answer=(
                "I couldn't find relevant information in our knowledge base. "
                "Please contact our branch or call our helpline for assistance."
            ),
            session_id=request.session_id,
        )

    context = _build_context(request.chunks)
    prompt_text = BANKING_PROMPT.format(context=context, question=request.query)

    logger.info(
        f"Generating answer | model={settings.ollama_model} "
        f"| chunks={len(request.chunks)} | query={request.query[:60]!r}"
    )

    t0 = time.perf_counter()
    try:
        llm = _get_llm()
        response = llm.invoke(prompt_text)
        answer = response.content.strip()
    except Exception as e:
        logger.exception("Ollama LLM call failed")
        raise HTTPException(
            status_code=503,
            detail=(
                f"LLM unavailable: {e}. "
                "Make sure Ollama is running: 'ollama serve' and "
                f"model is pulled: 'ollama pull {settings.ollama_model}'"
            ),
        )

    elapsed_ms = (time.perf_counter() - t0) * 1000
    logger.info(f"Generated in {elapsed_ms:.0f}ms")

    return GenerateResponse(raw_answer=answer, session_id=request.session_id)


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    # Quick connectivity check to Ollama
    try:
        import httpx
        r = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=3)
        ollama_status = "ok" if r.status_code == 200 else "unreachable"
        models = [m["name"] for m in r.json().get("models", [])]
    except Exception:
        ollama_status = "unreachable"
        models = []

    return HealthResponse(
        service="generator",
        status="ok" if ollama_status == "ok" else "degraded",
        details={
            "ollama_status": ollama_status,
            "model": settings.ollama_model,
            "available_models": models,
            "langsmith_enabled": settings.langchain_tracing_v2,
        },
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("services.generator.main:app", host="0.0.0.0", port=8002, reload=True)
