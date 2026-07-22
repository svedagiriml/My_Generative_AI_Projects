"""
shared/utils/vector_store.py
ChromaDB wrapper — used by Ingestion Service (writes) and Retriever Service (reads).
"""
import logging
from functools import lru_cache
from typing import Optional

from langchain.schema import Document
from langchain_chroma import Chroma

from shared.config.settings import get_settings
from shared.utils.logging_utils import setup_logger

logger = setup_logger("vector_store")
settings = get_settings()

_store: Optional[Chroma] = None


def _get_embeddings():
    """Free local embeddings via HuggingFace sentence-transformers."""
    from langchain_community.embeddings import HuggingFaceEmbeddings
    return HuggingFaceEmbeddings(
        model_name=settings.embedding_model,
        model_kwargs={"device": settings.embedding_device},
        encode_kwargs={"normalize_embeddings": True},
    )


def get_store() -> Chroma:
    global _store
    if _store is None:
        logger.info(
            f"Init ChromaDB: collection={settings.chroma_collection_name} "
            f"at {settings.chroma_persist_dir}"
        )
        _store = Chroma(
            collection_name=settings.chroma_collection_name,
            embedding_function=_get_embeddings(),
            persist_directory=settings.chroma_persist_dir,
        )
    return _store


def add_documents(docs: list[Document]) -> int:
    """Upsert documents. Returns number added."""
    if not docs:
        return 0
    store = get_store()
    # Use chunk_id from metadata as Chroma ID for idempotency
    ids = [d.metadata.get("chunk_id", None) for d in docs]
    store.add_documents(docs, ids=ids)
    return len(docs)


def delete_by_source(source_filename: str) -> int:
    """Delete all chunks from a given source file (used by CDC re-ingest)."""
    store = get_store()
    results = store.get(where={"source": source_filename})
    ids_to_delete = results.get("ids", [])
    if ids_to_delete:
        store.delete(ids=ids_to_delete)
        logger.info(f"Deleted {len(ids_to_delete)} chunks for source: {source_filename}")
    return len(ids_to_delete)


def similarity_search_with_score(
    query: str,
    k: int = None,
    score_threshold: float = None,
) -> list[tuple[Document, float]]:
    k = k or settings.top_k_retrieval
    threshold = score_threshold if score_threshold is not None else settings.retrieval_score_threshold
    store = get_store()
    results = store.similarity_search_with_relevance_scores(query, k=k)
    # Filter by minimum similarity threshold
    return [(doc, score) for doc, score in results if score >= threshold]


def collection_count() -> int:
    try:
        return get_store()._collection.count()
    except Exception:
        return 0
