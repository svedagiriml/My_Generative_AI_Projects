"""
shared/models/schemas.py
Pydantic models shared across Retriever, Generator, Guardrail, and Gateway services.
"""
from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


# ── Retriever ─────────────────────────────────────────────────────────────────

class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=1000)
    top_k: Optional[int] = Field(None, ge=1, le=20)
    session_id: Optional[str] = None


class ChunkResult(BaseModel):
    chunk_id: str
    content: str
    source: str
    page: Optional[int] = None
    chunk_type: str = "paragraph"       # "paragraph" | "table" | "heading"
    section_heading: Optional[str] = None
    score: float
    metadata: dict = {}


class RetrieveResponse(BaseModel):
    query: str
    chunks: list[ChunkResult]
    retrieval_ms: float


# ── Generator ─────────────────────────────────────────────────────────────────

class GenerateRequest(BaseModel):
    query: str
    chunks: list[ChunkResult]
    session_id: Optional[str] = None


class GenerateResponse(BaseModel):
    raw_answer: str                     # answer before guardrail
    session_id: Optional[str] = None


# ── Guardrail ─────────────────────────────────────────────────────────────────

class GuardrailRequest(BaseModel):
    text: str
    session_id: Optional[str] = None


class PIIMatch(BaseModel):
    pii_type: str
    original: str
    replacement: str
    start: int
    end: int


class GuardrailResponse(BaseModel):
    original_text: str
    sanitised_text: str
    pii_found: list[PIIMatch]
    pii_count: int
    session_id: Optional[str] = None


# ── Gateway (end-to-end) ──────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000)
    session_id: Optional[str] = None
    top_k: Optional[int] = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[ChunkResult]
    pii_redacted: int = 0
    session_id: Optional[str] = None
    latency_ms: dict = {}               # per-stage latency breakdown


# ── Ingestion ─────────────────────────────────────────────────────────────────

class IngestResponse(BaseModel):
    message: str
    files_processed: list[str]
    files_skipped: list[str]            # CDC: already-ingested files
    chunks_added: int
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class HealthResponse(BaseModel):
    service: str
    status: str
    details: dict = {}
