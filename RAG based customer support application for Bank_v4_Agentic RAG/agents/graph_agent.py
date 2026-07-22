"""
agents/graph_agent.py — LangGraph agent orchestration

LangGraph workflow:
  START
    → query_router        (classify intent, extract entities)
    → parallel_retrieval  (fan-out: vector + graph concurrently)
    → context_merger      (deduplicate, rank, build context string)
    → llm_generator       (Ollama Mistral — grounded answer)
    → guardrail_node      (PII redaction)
  END

Conditional edges:
  query_router → [vector_only | graph_only | both | web_augmented]
  llm_generator → [guardrail_node | need_more_context (loop back, max 2x)]
"""
from __future__ import annotations
import os, time, re
from typing import Literal
from langchain_community.chat_models import ChatOllama
from langchain.prompts import PromptTemplate
from langchain_core.messages import HumanMessage
from langgraph.graph import StateGraph, START, END

from agents.state import BankRAGState
from agents.tools import vector_search_tool, graph_search_tool, web_search_tool
from services.guardrail.pii import redact_pii
from shared.config.settings import get_settings
from shared.utils.logging_utils import setup_logger, ChunkLogger

logger = setup_logger("graph_agent")
settings = get_settings()

if settings.langchain_tracing_v2 and settings.langchain_api_key:
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = settings.langchain_api_key
    os.environ["LANGCHAIN_PROJECT"] = settings.langchain_project

chunk_logger = ChunkLogger(settings.chunk_log_file)

BANKING_PROMPT = PromptTemplate(
    input_variables=["context", "question", "intent"],
    template="""You are a knowledgeable and empathetic bank customer support specialist
for retail loan products: home loans, personal loans, car loans, education loans,
and loan against property.

INTENT DETECTED: {intent}

INSTRUCTIONS:
- Answer ONLY using the CONTEXT provided below.
- If context is insufficient, say: "I don't have enough information on that.
  Please contact our branch or helpline."
- Never invent interest rates, percentages, eligibility criteria, or policy terms.
- For comparison questions, use the structured graph data (marked [GRAPH]).
- For factual questions, prefer vector chunks (marked [VECTOR]).
- Be concise, professional, and empathetic.
- If tables are in context, reference them directly.

══════════════ CONTEXT ══════════════
{context}
═════════════════════════════════════

Customer Question: {question}

Answer:"""
)


# ── Node 1: Query Router ───────────────────────────────────────────────────────
def query_router(state: BankRAGState) -> BankRAGState:
    """Classify query intent and extract entities."""
    t0 = time.perf_counter()
    q = state["question"].lower()

    # Intent classification
    if any(w in q for w in ["compar", "difference", "vs", "versus", "better than"]):
        intent = "comparison"
    elif any(w in q for w in ["document", "required", "need to submit", "eligib"]):
        intent = "eligibility"
    elif any(w in q for w in ["how to", "process", "step", "apply", "procedure"]):
        intent = "procedure"
    elif any(w in q for w in ["rate", "interest", "emi", "tenure", "fee", "charge"]):
        intent = "features"
    elif any(w in q for w in ["rbi", "nhb", "regulated", "circular", "guideline"]):
        intent = "regulatory"
    else:
        intent = "general"

    # Entity extraction
    loan_types = []
    for lp in ["home loan", "personal loan", "car loan", "education loan",
               "loan against property"]:
        if lp in q:
            loan_types.append(lp.title())

    elapsed = (time.perf_counter() - t0) * 1000
    logger.info(f"Router: intent={intent} entities={loan_types}")
    return {
        **state,
        "intent": intent,
        "entities": loan_types,
        "tool_calls": ["query_router"],
        "latency_ms": {**state.get("latency_ms", {}), "router_ms": round(elapsed, 1)},
    }


# ── Node 2a: Vector Retrieval ─────────────────────────────────────────────────
def vector_retrieval_node(state: BankRAGState) -> BankRAGState:
    from shared.utils.vector_store import similarity_search
    from shared.models.schemas import VectorChunk
    t0 = time.perf_counter()

    results = similarity_search(
        state["question"], k=settings.top_k_vector,
        threshold=settings.retrieval_score_threshold
    )
    chunks = []
    for doc, score in results:
        meta = doc.metadata
        chunks.append(VectorChunk(
            chunk_id=meta.get("chunk_id", ""),
            content=doc.page_content,
            source=meta.get("source", "unknown"),
            page=meta.get("page"),
            chunk_type=meta.get("chunk_type", "paragraph"),
            section_heading=meta.get("section_heading", ""),
            score=round(float(score), 4),
        ))

    elapsed = (time.perf_counter() - t0) * 1000
    logger.info(f"Vector retrieval: {len(chunks)} chunks in {elapsed:.0f}ms")
    return {
        **state,
        "vector_results": chunks,
        "tool_calls": ["vector_retrieval"],
        "latency_ms": {**state.get("latency_ms", {}), "vector_ms": round(elapsed, 1)},
    }


# ── Node 2b: Graph Retrieval ──────────────────────────────────────────────────
def graph_retrieval_node(state: BankRAGState) -> BankRAGState:
    from graph.neo4j.graph_retriever import retrieve_from_graph
    t0 = time.perf_counter()

    graph_results = retrieve_from_graph(state["question"], top_k=settings.top_k_graph)
    elapsed = (time.perf_counter() - t0) * 1000
    logger.info(f"Graph retrieval: {len(graph_results)} entities in {elapsed:.0f}ms")
    return {
        **state,
        "graph_results": graph_results,
        "tool_calls": ["graph_retrieval"],
        "latency_ms": {**state.get("latency_ms", {}), "graph_ms": round(elapsed, 1)},
    }


# ── Node 3: Context Merger ────────────────────────────────────────────────────
def context_merger(state: BankRAGState) -> BankRAGState:
    """Merge and format vector + graph results into a single context string."""
    parts = []

    # Vector chunks (sorted by score desc)
    sorted_chunks = sorted(state.get("vector_results", []),
                           key=lambda c: c.score, reverse=True)
    for c in sorted_chunks[:settings.top_k_vector]:
        heading = f" § {c.section_heading}" if c.section_heading else ""
        src = f"{c.source} p.{c.page}"
        parts.append(f"[VECTOR | {c.chunk_type.upper()} | {src}{heading} | score={c.score:.3f}]\n{c.content}")

    # Graph results
    for r in state.get("graph_results", []):
        text = f"[GRAPH | {r.entity_type}: {r.entity}]"
        if r.properties:
            props_str = ", ".join(f"{k}={v}" for k, v in list(r.properties.items())[:5] if v)
            text += f"\n  Properties: {props_str}"
        if r.relationships:
            rels_str = "; ".join(str(rel)[:60] for rel in r.relationships[:4])
            text += f"\n  Relationships: {rels_str}"
        parts.append(text)

    # Web snippets
    for snippet in state.get("web_snippets", [])[:2]:
        parts.append(f"[WEB]\n{snippet[:500]}")

    context = "\n\n---\n\n".join(parts) if parts else "No context retrieved."

    # Log
    chunk_logger.log(
        query=state["question"],
        vector_chunks=sorted_chunks,
        graph_results=state.get("graph_results", []),
        session_id=state.get("session_id"),
    )

    return {**state, "tool_calls": ["context_merger"],
            "_context_str": context}  # store for generator


# ── Node 4: LLM Generator ─────────────────────────────────────────────────────
def llm_generator(state: BankRAGState) -> BankRAGState:
    context = state.get("_context_str", "No context available.")
    intent  = state.get("intent", "general")
    t0 = time.perf_counter()

    prompt = BANKING_PROMPT.format(
        context=context,
        question=state["question"],
        intent=intent,
    )

    try:
        llm = ChatOllama(
            model=settings.ollama_model,
            base_url=settings.ollama_base_url,
            temperature=settings.llm_temperature,
            num_predict=settings.llm_max_tokens,
        )
        response = llm.invoke(prompt)
        raw_answer = response.content.strip()
    except Exception as e:
        logger.error(f"LLM generation failed: {e}")
        raw_answer = ("I'm unable to generate a response right now. "
                      "Please contact our branch or helpline for assistance.")

    elapsed = (time.perf_counter() - t0) * 1000
    logger.info(f"LLM generator: {elapsed:.0f}ms | answer={len(raw_answer)} chars")
    return {
        **state,
        "raw_answer": raw_answer,
        "iterations": state.get("iterations", 0) + 1,
        "tool_calls": ["llm_generator"],
        "latency_ms": {**state.get("latency_ms", {}), "generation_ms": round(elapsed, 1)},
    }


# ── Node 5: Guardrail ─────────────────────────────────────────────────────────
def guardrail_node(state: BankRAGState) -> BankRAGState:
    t0 = time.perf_counter()
    sanitised, matches = redact_pii(state["raw_answer"])
    elapsed = (time.perf_counter() - t0) * 1000

    if matches:
        logger.warning(f"Guardrail: {len(matches)} PII items redacted — "
                       f"{[m.pii_type for m in matches]}")
    return {
        **state,
        "final_answer": sanitised,
        "pii_redacted": len(matches),
        "tool_calls": ["guardrail"],
        "latency_ms": {**state.get("latency_ms", {}), "guardrail_ms": round(elapsed, 1)},
    }


# ── Conditional edge: should we loop for more context? ────────────────────────
def should_continue(state: BankRAGState) -> Literal["guardrail_node", "vector_retrieval_node"]:
    """
    If answer is too short and we haven't iterated too many times,
    re-retrieve with a refined query. Otherwise proceed to guardrail.
    """
    answer = state.get("raw_answer", "")
    iterations = state.get("iterations", 0)
    insufficient = len(answer) < 50 or "don't have" in answer.lower()

    if insufficient and iterations < 2:
        logger.info(f"Answer insufficient (iter={iterations}) — re-retrieving")
        return "vector_retrieval_node"
    return "guardrail_node"


# ── Build the LangGraph ────────────────────────────────────────────────────────
def build_agent() -> StateGraph:
    graph = StateGraph(BankRAGState)

    # Add nodes
    graph.add_node("query_router",         query_router)
    graph.add_node("vector_retrieval_node", vector_retrieval_node)
    graph.add_node("graph_retrieval_node",  graph_retrieval_node)
    graph.add_node("context_merger",       context_merger)
    graph.add_node("llm_generator",        llm_generator)
    graph.add_node("guardrail_node",       guardrail_node)

    # Edges
    graph.add_edge(START,                  "query_router")
    graph.add_edge("query_router",         "vector_retrieval_node")
    graph.add_edge("query_router",         "graph_retrieval_node")
    graph.add_edge("vector_retrieval_node","context_merger")
    graph.add_edge("graph_retrieval_node", "context_merger")
    graph.add_edge("context_merger",       "llm_generator")
    graph.add_conditional_edges("llm_generator", should_continue, {
        "guardrail_node":       "guardrail_node",
        "vector_retrieval_node":"vector_retrieval_node",
    })
    graph.add_edge("guardrail_node", END)

    return graph.compile(recursion_limit=settings.agent_recursion_limit)


# Singleton compiled agent
_compiled_agent = None

def get_agent():
    global _compiled_agent
    if _compiled_agent is None:
        _compiled_agent = build_agent()
    return _compiled_agent


async def run_agent(question: str, session_id: str | None = None,
                    use_graph: bool = True) -> BankRAGState:
    """Run the full agentic RAG pipeline for a question."""
    agent = get_agent()
    initial_state: BankRAGState = {
        "question":       question,
        "session_id":     session_id,
        "intent":         None,
        "entities":       [],
        "vector_results": [],
        "graph_results":  [] if not use_graph else [],
        "web_snippets":   [],
        "raw_answer":     "",
        "final_answer":   "",
        "pii_redacted":   0,
        "iterations":     0,
        "tool_calls":     [],
        "error":          None,
        "latency_ms":     {},
    }
    result = await agent.ainvoke(initial_state)
    return result
