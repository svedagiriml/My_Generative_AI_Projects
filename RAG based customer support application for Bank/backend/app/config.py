"""
config.py — centralised settings loaded from .env
"""
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # LLM
    openai_api_key: str = ""
    openai_model: str = "gpt-3.5-turbo"
    openai_embedding_model: str = "text-embedding-3-small"

    # Embeddings
    embedding_provider: str = "openai"          # "openai" | "local"
    local_embedding_model: str = "BAAI/bge-small-en-v1.5"

    # Vector store
    chroma_persist_dir: str = "./chroma_db"
    chroma_collection_name: str = "bankrag_loans"

    # RAG
    chunk_size: int = 800
    chunk_overlap: int = 150
    top_k_retrieval: int = 5
    max_tokens_response: int = 1024

    # App
    app_title: str = "BankRAG - Loan Support Assistant"
    app_version: str = "1.0.0"
    allowed_origins: str = "*"

    @property
    def origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",")]


@lru_cache
def get_settings() -> Settings:
    return Settings()
