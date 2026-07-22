"""shared/models/schemas.py — Pydantic models for BankRAG v4"""
from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime


# ── Source types ───────────────────────────────────────────────────────────────
SourceType = Literal["vector", "graph", "web", "merged"]

class VectorChunk(BaseModel):
    chunk_id: str
    content: str
    source: str
    page: Optional[int] = None
    chunk_type: str = "paragraph"
    section_heading: Optional[str] = None
    score: float
    source_type: SourceType = "vector"

class GraphResult(BaseModel):
    entity: str
    entity_type: str
    relationships: list[dict] = []
    properties: dict = {}
    cypher_query: str = ""
    source_type: SourceType = "graph"

class MergedContext(BaseModel):
    vector_chunks: list[VectorChunk] = []
    graph_results: list[GraphResult] = []
    web_snippets: list[str] = []
    total_tokens_approx: int = 0

# ── Agent state ────────────────────────────────────────────────────────────────
class AgentState(BaseModel):
    """LangGraph state passed between agent nodes."""
    question: str
    session_id: Optional[str] = None
    intent: Optional[str] = None           # "comparison"|"eligibility"|"procedure"|"general"
    entities: list[str] = []               # extracted named entities
    vector_results: list[VectorChunk] = []
    graph_results: list[GraphResult] = []
    web_snippets: list[str] = []
    merged_context: Optional[MergedContext] = None
    raw_answer: str = ""
    final_answer: str = ""
    pii_redacted: int = 0
    iterations: int = 0
    tool_calls: list[str] = []
    error: Optional[str] = None
    latency_ms: dict = {}

# ── API request / response ─────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000)
    session_id: Optional[str] = None
    top_k: Optional[int] = None
    use_graph: bool = True
    use_web: bool = False

class SourceCitation(BaseModel):
    source_type: SourceType
    content: str
    source: Optional[str] = None
    score: Optional[float] = None
    entity: Optional[str] = None

class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceCitation] = []
    intent: Optional[str] = None
    entities: list[str] = []
    pii_redacted: int = 0
    tool_calls: list[str] = []
    session_id: Optional[str] = None
    latency_ms: dict = {}

# ── Ingestion ──────────────────────────────────────────────────────────────────
class IngestResponse(BaseModel):
    message: str
    files_processed: list[str]
    files_skipped: list[str]
    vector_chunks_added: int
    graph_entities_added: int
    graph_relationships_added: int
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class HealthResponse(BaseModel):
    service: str
    status: str
    details: dict = {}
