"""
shared/config/settings.py
Centralised settings loaded from .env
All models are FREE (HuggingFace / Ollama — no paid API keys needed).
"""
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from pathlib import Path


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Embedding model (FREE — runs locally via HuggingFace) ──────────────────
    # BAAI/bge-small-en-v1.5 is a top-ranked free embedding model on MTEB
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_device: str = "cpu"           # "cuda" if GPU available

    # ── LLM (FREE — served locally via Ollama) ─────────────────────────────────
    # Options: "mistral", "llama3", "phi3", "gemma2", "qwen2"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "mistral"           # pull with: ollama pull mistral
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1024

    # ── ChromaDB ───────────────────────────────────────────────────────────────
    chroma_persist_dir: str = "./data/chroma_db"
    chroma_collection_name: str = "bankrag_loans"

    # ── Chunking ───────────────────────────────────────────────────────────────
    # Structure-aware: each logical block (paragraph/table) = 1 chunk
    max_chunk_chars: int = 1500            # max chars per chunk before splitting
    min_chunk_chars: int = 80             # discard noise chunks below this
    chunk_overlap_chars: int = 100        # overlap between split-paragraphs

    # ── Retrieval ──────────────────────────────────────────────────────────────
    top_k_retrieval: int = 5
    retrieval_score_threshold: float = 0.30   # min cosine similarity

    # ── CDC (Change Data Capture) ──────────────────────────────────────────────
    cdc_state_file: str = "./data/cdc_state.json"  # tracks file hashes

    # ── Service URLs ───────────────────────────────────────────────────────────
    retriever_url: str = "http://localhost:8001"
    generator_url: str = "http://localhost:8002"
    guardrail_url: str = "http://localhost:8003"
    ingestion_url: str = "http://localhost:8004"

    # ── LangSmith (model monitoring) ───────────────────────────────────────────
    langchain_tracing_v2: bool = False     # set True + add key to enable
    langchain_api_key: str = ""
    langchain_project: str = "bankrag-v2"
    langchain_endpoint: str = "https://api.smith.langchain.com"

    # ── Logging ────────────────────────────────────────────────────────────────
    log_level: str = "INFO"
    log_retrieved_chunks: bool = True      # log chunks for each query
    chunk_log_file: str = "./data/logs/retrieved_chunks.jsonl"

    @property
    def data_pdf_dir(self) -> Path:
        return Path("./data/pdfs")

    @property
    def log_dir(self) -> Path:
        return Path("./data/logs")


@lru_cache
def get_settings() -> Settings:
    return Settings()
