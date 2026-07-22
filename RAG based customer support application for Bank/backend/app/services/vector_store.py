"""
vector_store.py — ChromaDB operations: add, retrieve, inspect
"""
import logging
from typing import List, Tuple

from langchain.schema import Document
from langchain_chroma import Chroma

from app.config import get_settings
from app.services.embeddings import get_embedding_model

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Singleton vector store ─────────────────────────────────────────────────────
_vector_store: Chroma | None = None


def get_vector_store() -> Chroma:
    """Return (or initialise) the singleton ChromaDB vector store."""
    global _vector_store
    if _vector_store is None:
        logger.info(f"Initialising ChromaDB at: {settings.chroma_persist_dir}")
        _vector_store = Chroma(
            collection_name=settings.chroma_collection_name,
            embedding_function=get_embedding_model(),
            persist_directory=settings.chroma_persist_dir,
        )
    return _vector_store


def add_documents(documents: List[Document]) -> int:
    """
    Embed and persist a list of Documents into ChromaDB.
    Returns the number of chunks added.
    """
    if not documents:
        logger.warning("add_documents called with empty list.")
        return 0

    vs = get_vector_store()

    # De-duplicate by content hash to avoid re-ingesting the same PDF
    existing_ids = set(vs.get()["ids"]) if vs.get()["ids"] else set()
    new_docs = []
    for doc in documents:
        doc_id = _make_id(doc)
        if doc_id not in existing_ids:
            new_docs.append(doc)

    if not new_docs:
        logger.info("All documents already present in vector store — skipping.")
        return 0

    logger.info(f"Adding {len(new_docs)} new chunks to ChromaDB …")
    vs.add_documents(new_docs)
    logger.info("Done.")
    return len(new_docs)


def similarity_search_with_score(
    query: str, k: int = None
) -> List[Tuple[Document, float]]:
    """Retrieve top-k chunks most relevant to query, with cosine similarity scores."""
    k = k or settings.top_k_retrieval
    vs = get_vector_store()
    results = vs.similarity_search_with_relevance_scores(query, k=k)
    return results


def get_retriever(k: int = None):
    """Return a LangChain retriever for use in chains."""
    k = k or settings.top_k_retrieval
    return get_vector_store().as_retriever(
        search_type="similarity",
        search_kwargs={"k": k},
    )


def collection_count() -> int:
    """Number of chunks currently stored."""
    try:
        return get_vector_store()._collection.count()
    except Exception:
        return 0


# ── Helpers ────────────────────────────────────────────────────────────────────

def _make_id(doc: Document) -> str:
    """Deterministic ID from source + page number + first 80 chars."""
    source = doc.metadata.get("source", "unknown")
    page = doc.metadata.get("page", 0)
    snippet = doc.page_content[:80].replace(" ", "_")
    return f"{source}__p{page}__{snippet}"
