"""
schemas.py — request / response models
"""
from pydantic import BaseModel, Field
from typing import Optional


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000,
                          description="User's loan-related question")
    session_id: Optional[str] = Field(None, description="Optional session ID for conversation continuity")
    top_k: Optional[int] = Field(None, ge=1, le=20, description="Override default retrieval count")


class SourceChunk(BaseModel):
    content: str
    source: str
    page: Optional[int] = None
    score: Optional[float] = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceChunk]
    session_id: Optional[str] = None


class IngestResponse(BaseModel):
    message: str
    files_processed: list[str]
    chunks_added: int


class HealthResponse(BaseModel):
    status: str
    vector_store_count: int
    embedding_provider: str
    llm_model: str
