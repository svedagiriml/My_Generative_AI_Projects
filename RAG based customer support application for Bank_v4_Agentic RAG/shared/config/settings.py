"""shared/config/settings.py — BankRAG v4 Agentic RAG"""
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from pathlib import Path


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # LLM (free local Ollama)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "mistral"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1024

    # Embeddings (free HuggingFace)
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_device: str = "cpu"

    # ChromaDB vector store
    chroma_persist_dir: str = "./data/chroma_db"
    chroma_collection_name: str = "bankrag_v4"

    # Neo4j knowledge graph
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "bankrag2024"
    neo4j_database: str = "neo4j"

    # Chunking
    max_chunk_chars: int = 1500
    min_chunk_chars: int = 80
    chunk_overlap_chars: int = 100

    # Retrieval
    top_k_vector: int = 5
    top_k_graph: int = 5
    retrieval_score_threshold: float = 0.30
    max_merged_context: int = 10

    # CDC
    cdc_state_file: str = "./data/cdc_state.json"

    # Agent
    agent_max_iterations: int = 6
    agent_recursion_limit: int = 20

    # Service URLs
    api_url: str = "http://localhost:8000"
    guardrail_url: str = "http://localhost:8003"

    # LangSmith monitoring
    langchain_tracing_v2: bool = False
    langchain_api_key: str = ""
    langchain_project: str = "bankrag-v4"
    langchain_endpoint: str = "https://api.smith.langchain.com"

    # Logging
    log_level: str = "INFO"
    log_retrieved_chunks: bool = True
    chunk_log_file: str = "./data/logs/retrieved_chunks.jsonl"

    @property
    def data_pdf_dir(self) -> Path:
        return Path(self.chroma_persist_dir).parent / "pdfs"


@lru_cache
def get_settings() -> Settings:
    return Settings()
