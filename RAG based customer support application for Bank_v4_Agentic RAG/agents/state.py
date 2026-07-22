"""agents/state.py — LangGraph TypedDict state"""
from __future__ import annotations
from typing import TypedDict, Annotated, Optional
import operator
from shared.models.schemas import VectorChunk, GraphResult


class BankRAGState(TypedDict):
    """
    Mutable state passed between every LangGraph node.
    Lists use operator.add as the reducer so nodes can append to them.
    """
    question:       str
    session_id:     Optional[str]
    intent:         Optional[str]
    entities:       Annotated[list[str],          operator.add]
    vector_results: Annotated[list[VectorChunk],  operator.add]
    graph_results:  Annotated[list[GraphResult],  operator.add]
    web_snippets:   Annotated[list[str],          operator.add]
    raw_answer:     str
    final_answer:   str
    pii_redacted:   int
    iterations:     int
    tool_calls:     Annotated[list[str],          operator.add]
    error:          Optional[str]
    latency_ms:     dict
