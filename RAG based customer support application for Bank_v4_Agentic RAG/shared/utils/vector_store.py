"""shared/utils/vector_store.py — ChromaDB wrapper for v4"""
from __future__ import annotations
from functools import lru_cache
from langchain.schema import Document
from langchain_chroma import Chroma
from shared.config.settings import get_settings
from shared.utils.logging_utils import setup_logger

logger = setup_logger("vector_store")
settings = get_settings()
_store: Chroma | None = None


def _get_embeddings():
    from langchain_community.embeddings import HuggingFaceEmbeddings
    return HuggingFaceEmbeddings(
        model_name=settings.embedding_model,
        model_kwargs={"device": settings.embedding_device},
        encode_kwargs={"normalize_embeddings": True},
    )


def get_store() -> Chroma:
    global _store
    if _store is None:
        _store = Chroma(
            collection_name=settings.chroma_collection_name,
            embedding_function=_get_embeddings(),
            persist_directory=settings.chroma_persist_dir,
        )
    return _store


def add_documents(docs: list[Document]) -> int:
    if not docs:
        return 0
    ids = [d.metadata.get("chunk_id") for d in docs]
    get_store().add_documents(docs, ids=ids)
    return len(docs)


def delete_by_source(source: str) -> int:
    store = get_store()
    results = store.get(where={"source": source})
    ids = results.get("ids", [])
    if ids:
        store.delete(ids=ids)
    return len(ids)


def similarity_search(query: str, k: int = None, threshold: float = None):
    k = k or settings.top_k_vector
    threshold = threshold if threshold is not None else settings.retrieval_score_threshold
    results = get_store().similarity_search_with_relevance_scores(query, k=k)
    return [(doc, score) for doc, score in results if score >= threshold]


def collection_count() -> int:
    try:
        return get_store()._collection.count()
    except Exception:
        return 0
