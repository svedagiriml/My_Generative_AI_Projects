"""
agents/tools.py — LangChain tools used by the BankRAG agent.

Tools:
  vector_search_tool   — semantic search in ChromaDB
  graph_search_tool    — Cypher query on Neo4j knowledge graph
  web_search_tool      — DuckDuckGo search for regulatory lookups
  guardrail_tool       — PII redaction (inline, no HTTP call needed)
"""
from __future__ import annotations
import time
from langchain.tools import tool
from shared.config.settings import get_settings
from shared.utils.vector_store import similarity_search
from shared.models.schemas import VectorChunk, GraphResult
from graph.neo4j.graph_retriever import retrieve_from_graph
from services.guardrail.pii import redact_pii
from shared.utils.logging_utils import setup_logger

logger = setup_logger("agent_tools")
settings = get_settings()


@tool("vector_search", return_direct=False)
def vector_search_tool(query: str) -> str:
    """
    Search the ChromaDB vector store for semantically similar loan knowledge chunks.
    Use this for specific factual questions about loan products, eligibility, rates,
    documentation requirements, and procedures.
    Input: natural-language query string.
    Returns: structured text of top-K relevant chunks.
    """
    t0 = time.perf_counter()
    results = similarity_search(query, k=settings.top_k_vector,
                                threshold=settings.retrieval_score_threshold)
    elapsed = (time.perf_counter() - t0) * 1000
    logger.info(f"vector_search: {len(results)} results in {elapsed:.0f}ms")

    if not results:
        return "No relevant chunks found in vector store."

    parts = []
    for doc, score in results:
        meta = doc.metadata
        chunk_type = meta.get("chunk_type", "paragraph")
        heading = meta.get("section_heading", "")
        src = f"{meta.get('source','?')} p.{meta.get('page','?')}"
        parts.append(
            f"[{chunk_type.upper()} | {src} | score={score:.3f}"
            + (f" | §{heading}" if heading else "") + "]\n"
            + doc.page_content
        )
    return "\n\n---\n\n".join(parts)


@tool("graph_search", return_direct=False)
def graph_search_tool(query: str) -> str:
    """
    Query the Neo4j knowledge graph for structured information about loan products,
    their relationships, requirements, features, and regulatory bodies.
    Use this for comparison questions, entity-relationship queries, or when you
    need structured facts (e.g. "which documents are required for a home loan?",
    "how does home loan compare to personal loan?").
    Input: natural-language query string.
    Returns: structured graph facts.
    """
    t0 = time.perf_counter()
    results = retrieve_from_graph(query, top_k=settings.top_k_graph)
    elapsed = (time.perf_counter() - t0) * 1000
    logger.info(f"graph_search: {len(results)} entities in {elapsed:.0f}ms")

    if not results:
        return "No relevant graph entities found."

    parts = []
    for r in results:
        part = f"[GRAPH | {r.entity_type}: {r.entity}]"
        if r.properties:
            props = {k: v for k, v in r.properties.items()
                     if v and k not in ["name"]}
            if props:
                part += f"\nProperties: {props}"
        if r.relationships:
            part += f"\nRelationships ({len(r.relationships)}): "
            part += ", ".join(str(rel) for rel in r.relationships[:5])
        parts.append(part)
    return "\n\n".join(parts)


@tool("web_search", return_direct=False)
def web_search_tool(query: str) -> str:
    """
    Search the web for current regulatory information, RBI circulars, or
    recent policy updates that may not be in the local knowledge base.
    Use ONLY when the question refers to recent regulatory changes, current
    interest rates, or information clearly beyond the knowledge base.
    Input: specific search query.
    Returns: top web search snippets.
    """
    try:
        from langchain_community.tools import DuckDuckGoSearchRun
        ddg = DuckDuckGoSearchRun()
        result = ddg.run(query + " site:rbi.org.in OR site:nhb.org.in")
        logger.info(f"web_search: query={query[:60]!r}")
        return f"[WEB SEARCH RESULT]\n{result[:2000]}"
    except Exception as e:
        logger.warning(f"Web search failed: {e}")
        return f"Web search unavailable: {e}"


@tool("guardrail_check", return_direct=False)
def guardrail_tool(text: str) -> str:
    """
    Detect and redact PII from text before returning to the user.
    Always apply this to the final answer before presenting it.
    Input: any text that might contain PII.
    Returns: sanitised text with PII replaced by typed placeholders.
    """
    sanitised, matches = redact_pii(text)
    n = len(matches)
    types = list(set(m.pii_type for m in matches))
    suffix = f"\n[Guardrail: {n} PII item(s) redacted: {types}]" if n else ""
    return sanitised + suffix


ALL_TOOLS = [vector_search_tool, graph_search_tool, web_search_tool, guardrail_tool]
