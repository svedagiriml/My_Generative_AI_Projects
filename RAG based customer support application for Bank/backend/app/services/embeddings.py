"""
embeddings.py — embedding model abstraction (OpenAI or local HuggingFace)
"""
import logging
from functools import lru_cache

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


@lru_cache(maxsize=1)
def get_embedding_model():
    """
    Returns the configured embedding model.
    Cached so the model is loaded once per process.

    Providers:
      - "openai"  → OpenAIEmbeddings (needs OPENAI_API_KEY)
      - "local"   → HuggingFaceEmbeddings (runs on CPU/GPU, no API key)
    """
    provider = settings.embedding_provider.lower()

    if provider == "openai":
        from langchain_openai import OpenAIEmbeddings
        logger.info(f"Using OpenAI embeddings: {settings.openai_embedding_model}")
        return OpenAIEmbeddings(
            model=settings.openai_embedding_model,
            openai_api_key=settings.openai_api_key,
        )

    elif provider == "local":
        from langchain_community.embeddings import HuggingFaceEmbeddings
        logger.info(f"Using local HuggingFace embeddings: {settings.local_embedding_model}")
        return HuggingFaceEmbeddings(
            model_name=settings.local_embedding_model,
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )

    else:
        raise ValueError(
            f"Unknown EMBEDDING_PROVIDER='{provider}'. Choose 'openai' or 'local'."
        )
