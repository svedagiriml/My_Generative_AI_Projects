"""
main.py — FastAPI application entry point
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routes import chat, ingest
from app.models.schemas import HealthResponse
from app.services.vector_store import collection_count

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()


# ── Lifespan ───────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("═" * 60)
    logger.info(f"  {settings.app_title}  v{settings.app_version}")
    logger.info(f"  Embedding provider : {settings.embedding_provider}")
    logger.info(f"  LLM model          : {settings.openai_model}")
    logger.info(f"  ChromaDB path      : {settings.chroma_persist_dir}")
    logger.info(f"  Knowledge chunks   : {collection_count()}")
    logger.info("═" * 60)
    yield
    logger.info("Shutting down BankRAG …")


# ── App ────────────────────────────────────────────────────────────────────────
app = FastAPI(
    title=settings.app_title,
    version=settings.app_version,
    description=(
        "RAG-based customer support chatbot for retail banking loan products. "
        "Answers questions about home loans, personal loans, car loans, and more "
        "using a PDF knowledge base stored in ChromaDB."
    ),
    lifespan=lifespan,
)

# CORS — allow frontend dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(chat.router)
app.include_router(ingest.router)


# ── Health check ───────────────────────────────────────────────────────────────
@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    return HealthResponse(
        status="ok",
        vector_store_count=collection_count(),
        embedding_provider=settings.embedding_provider,
        llm_model=settings.openai_model,
    )


@app.get("/", tags=["System"])
async def root():
    return {
        "message": "BankRAG API is running. See /docs for the interactive API explorer.",
        "docs": "/docs",
        "health": "/health",
    }
