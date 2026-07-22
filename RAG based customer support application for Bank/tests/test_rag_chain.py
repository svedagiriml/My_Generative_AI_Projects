"""
tests/test_rag_chain.py — unit tests for the RAG pipeline
Run with: pytest tests/ -v
"""
import pytest
from unittest.mock import patch, MagicMock

# ── Test: PDF chunking ────────────────────────────────────────────────────────
def test_chunk_documents():
    from app.services.pdf_loader import chunk_documents
    from langchain.schema import Document

    docs = [
        Document(
            page_content="A home loan, also called a mortgage, is a loan taken to purchase property. "
                         "The property itself serves as collateral for the loan. "
                         "Banks typically offer home loans up to 80% of the property value.",
            metadata={"source": "test.pdf", "page": 0}
        )
    ]
    chunks = chunk_documents(docs)
    assert len(chunks) >= 1
    assert all(len(c.page_content) > 20 for c in chunks)


# ── Test: Schema validation ───────────────────────────────────────────────────
def test_chat_request_validation():
    from app.models.schemas import ChatRequest

    req = ChatRequest(question="What is a home loan?")
    assert req.question == "What is a home loan?"
    assert req.top_k is None


def test_chat_request_min_length():
    from app.models.schemas import ChatRequest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ChatRequest(question="ab")  # too short


# ── Test: Vector store count returns int ──────────────────────────────────────
def test_collection_count_type():
    from app.services.vector_store import collection_count
    count = collection_count()
    assert isinstance(count, int)
    assert count >= 0


# ── Test: Health response model ───────────────────────────────────────────────
def test_health_schema():
    from app.models.schemas import HealthResponse
    h = HealthResponse(
        status="ok",
        vector_store_count=42,
        embedding_provider="openai",
        llm_model="gpt-3.5-turbo"
    )
    assert h.status == "ok"
    assert h.vector_store_count == 42
