# 🏦 BankRAG v4 — Agentic RAG with Knowledge Graphs

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://python.org)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.1.19-green.svg)](https://langchain-ai.github.io/langgraph/)
[![Neo4j](https://img.shields.io/badge/Neo4j-5.18-blue.svg)](https://neo4j.com)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-0.5-purple.svg)](https://trychroma.com)
[![Ollama](https://img.shields.io/badge/LLM-Ollama%20(Free)-orange.svg)](https://ollama.ai)
[![License: MIT](https://img.shields.io/badge/License-MIT-lightgrey.svg)](LICENSE)

An **Agentic RAG** system for retail banking customer support, combining:
- **LangGraph** for multi-step agent orchestration with conditional routing
- **Neo4j knowledge graph** for structured entity-relationship retrieval
- **ChromaDB vector store** for semantic chunk retrieval
- **Dual-sink ingestion** that populates both databases from the same PDF
- **100% free** local LLM (Ollama/Mistral) and embeddings (BAAI/bge-small-en-v1.5)

---

## Architecture Workflow

```
┌─────────────────────────────────────────────────────────────────────┐
│                         USER QUESTION                               │
│          "How does home loan compare to personal loan?"              │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    FastAPI Gateway  :8000                            │
│              Receives ChatRequest, invokes LangGraph agent           │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│              LangGraph Agent Orchestrator (agents/)                  │
│                                                                     │
│  ① query_router                                                     │
│     • Classifies intent: comparison | eligibility | features | ...  │
│     • Extracts entities: ["Home Loan", "Personal Loan"]              │
│     • Decides which retrieval tools to invoke                        │
│                           │                                         │
│            ┌──────────────┴──────────────┐                          │
│            ▼                             ▼                          │
│  ② vector_retrieval_node      ③ graph_retrieval_node               │
│     • Embeds query with            • Picks Cypher strategy:         │
│       BAAI/bge-small-en-v1.5         comparison | features |        │
│     • Searches ChromaDB              requirements | regulatory      │
│     • Returns top-K chunks         • Executes on Neo4j              │
│     • Logs to JSONL                • Returns GraphResult list       │
│                           │                                         │
│            └──────────────┴──────────────┐                          │
│                                          ▼                          │
│  ④ context_merger                                                   │
│     • Merges vector chunks + graph entities                          │
│     • Annotates each piece: [VECTOR|paragraph|source] or [GRAPH]    │
│     • Formats into single context string for LLM                    │
│                           │                                         │
│                           ▼                                         │
│  ⑤ llm_generator                                                   │
│     • Builds domain-specific banking prompt                          │
│     • Calls Ollama Mistral 7B (local, free)                         │
│     • Returns raw grounded answer                                   │
│           ┌───────────────┴───────────────┐                         │
│           ▼                               ▼                         │
│    (answer sufficient)          (answer too short — retry)          │
│           │                      loops back to ② max 2×             │
│           ▼                                                         │
│  ⑥ guardrail_node                                                  │
│     • 13 regex PII patterns (Aadhaar, PAN, mobile, email, ...)      │
│     • Redacts before returning to user                               │
│     • Returns pii_count in response                                 │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                  ChatResponse                                        │
│   answer, sources (vector+graph citations), intent, entities,        │
│   pii_redacted, tool_calls, latency_ms breakdown                    │
└─────────────────────────────────────────────────────────────────────┘
```

### Dual-Sink Ingestion Flow

```
PDF file
  │
  ▼  pdfplumber
PDF → Markdown (per page)
  │
  ▼  markdown_to_blocks()
StructuredBlocks: heading | paragraph | table
  │
  ├──────────────────────────────────┐
  ▼                                  ▼
ChromaDB SINK                   Neo4j SINK
BAAI/bge embed                  Entity extraction (regex NER)
Cosine index (HNSW)             Relationship inference
Chunk metadata stored           MERGE into graph
CDC hash → skip if unchanged    Idempotent Cypher MERGE
```

---

## Project Structure

```
bankrag_v4/
│
├── agents/
│   ├── state.py              LangGraph TypedDict state definition
│   ├── tools.py              LangChain @tool decorators (vector/graph/web/guardrail)
│   └── graph_agent.py        LangGraph StateGraph: nodes, edges, conditional routing
│
├── graph/
│   ├── neo4j/
│   │   ├── client.py         Neo4j driver wrapper, connection pool, run_query()
│   │   ├── entity_extractor.py  Regex NER → extract entities + infer relationships
│   │   └── graph_retriever.py   5 Cypher strategies auto-selected by intent
│   └── schema/
│       └── cypher_schema.cypher  Constraints, indexes, seed data
│
├── vector/
│   └── schema/
│       └── schema.sql        Logical relational schema for ChromaDB (documented)
│
├── services/
│   ├── api/
│   │   └── main.py           FastAPI gateway — single entry point :8000
│   ├── ingestion/
│   │   ├── pipeline.py       Dual-sink async ingestion (ChromaDB + Neo4j)
│   │   ├── chunker.py        PDF→Markdown→StructuredBlocks (from v3)
│   │   └── cdc.py            Change Data Capture (SHA-256 hashing)
│   └── guardrail/
│       └── pii.py            13 PII patterns (standalone, no HTTP service needed)
│
├── shared/
│   ├── config/settings.py    Pydantic settings (.env)
│   ├── models/schemas.py     Pydantic schemas for all services
│   └── utils/
│       ├── vector_store.py   ChromaDB CRUD wrapper
│       └── logging_utils.py  Structured logging + ChunkLogger (JSONL)
│
├── notebooks/
│   ├── 01_ingestion_pipeline.ipynb   Dual-sink ingestion walkthrough
│   ├── 02_langgraph_agent.ipynb      Node-by-node agent exploration
│   └── 03_graph_rag_neo4j.ipynb      Cypher strategies + comparison queries
│
├── docker/
│   └── Dockerfile.api
├── docker-compose.yml        Neo4j + Ollama + API + frontend
├── .env.example
├── requirements.txt
└── README.md
```

---

## Neo4j Knowledge Graph Schema

### Node Labels

| Label | Key Properties | Description |
|---|---|---|
| `LoanProduct` | name, loan_type, max_tenure_years, max_amount | Home Loan, Personal Loan, etc. |
| `Feature` | name, feature_type, value | Interest rates, LTV ratio, processing fees |
| `Requirement` | name, requirement_type, value | CIBIL score, age criteria |
| `Document` | name, doc_type | Salary slip, Form 16, PAN card, Aadhaar |
| `RegulatoryBody` | name, jurisdiction | RBI, NHB |
| `Chunk` | chunk_id, content_preview | Links entities back to source PDF chunks |

### Relationship Types

| Relationship | From → To | Meaning |
|---|---|---|
| `HAS_FEATURE` | LoanProduct → Feature | This loan has this rate/fee/LTV |
| `REQUIRES` | LoanProduct → Document/Requirement | Eligibility/documentation |
| `GOVERNED_BY` | LoanProduct → RegulatoryBody | Regulatory authority |
| `COMPARES_WITH` | LoanProduct → LoanProduct | Comparison axis (tenure, rate) |
| `DOCUMENTED_IN` | Feature/Requirement → Chunk | Traceability to source |

### 5 Cypher Retrieval Strategies

The `graph_retriever.py` auto-selects the right strategy based on query intent:

| Strategy | When used | Example query |
|---|---|---|
| `features` | Single loan product, rate/tenure/fee question | "What is the home loan interest rate?" |
| `requirements` | Documents/eligibility question | "What documents do I need for a car loan?" |
| `comparison` | 2+ loan products detected | "How does home loan compare to personal loan?" |
| `regulatory` | RBI/NHB/governance query | "Who regulates home loans in India?" |
| `fulltext` | No specific loan detected | "What is a secured loan?" |

---

## ChromaDB Vector Store Schema

See `vector/schema/schema.sql` for the complete documented schema. Key tables:

- `embeddings` — 384-dim float vectors (BAAI/bge-small-en-v1.5)
- `chunk_metadata` — source, page, chunk_type, section_heading, loan_type, cdc_hash
- `cdc_state` — SHA-256 file hashes for incremental ingestion
- `retrieval_log` — every query with retrieved chunk_ids and scores

The schema includes PostgreSQL + pgvector migration notes for production scale.

---

## Why Agentic RAG over Plain RAG?

| Capability | Plain RAG (v3) | Agentic RAG (v4) |
|---|---|---|
| Retrieval | Single vector search | Vector + graph + web, auto-selected |
| Comparison queries | ❌ struggles (needs structured data) | ✅ Neo4j Cypher returns exact structured comparison |
| Multi-hop reasoning | ❌ single retrieval step | ✅ agent can loop and re-retrieve |
| Query understanding | ❌ treat all queries same | ✅ intent classification routes to best tool |
| Traceability | Chunk source only | Chunk + entity + relationship citations |
| Retry on weak context | ❌ fixed pipeline | ✅ conditional edge re-triggers retrieval |

### When the Agent Uses the Graph

The knowledge graph particularly excels for:
- **Comparison queries** — "How does home loan compare to personal loan?" — Neo4j returns a structured record with both products' properties in one query, which vector search cannot do reliably
- **Entity traversal** — "What documents are required AND who regulates them?" — 2-hop Cypher query
- **Inverse queries** — "Which loans have tenure > 10 years?" — structured filter impossible with cosine similarity

---

## Quick Start

### Prerequisites

```bash
# 1. Neo4j Community (free)
docker run -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/bankrag2024 \
  neo4j:5.18-community

# 2. Ollama (free local LLM)
ollama pull mistral && ollama serve

# 3. Python environment
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### Initialize Neo4j Schema

```bash
# In Neo4j Browser (http://localhost:7474) paste and run:
# graph/schema/cypher_schema.cypher
```

### Ingest PDFs

Place PDFs in `data/pdfs/`, then:

```bash
PYTHONPATH=. python -m services.api.main   # start API
curl -X POST http://localhost:8000/api/ingest/directory
```

### Chat

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question":"How does home loan compare to personal loan?","use_graph":true}'
```

### Docker (all-in-one)

```bash
docker-compose up --build
# Open http://localhost:3000
```

---

## Notebooks

| Notebook | Pipeline | Key outputs |
|---|---|---|
| `01_ingestion_pipeline.ipynb` | PDF → ChromaDB + Neo4j | Entity extraction, graph visualisation |
| `02_langgraph_agent.ipynb` | LangGraph node-by-node | Intent classification, context merger, graph topology |
| `03_graph_rag_neo4j.ipynb` | Graph RAG deep-dive | Cypher strategies, comparison queries, latency analysis |

---

## API Reference

### `POST /api/chat`
```json
{ "question": "...", "use_graph": true, "use_web": false, "top_k": 5 }
```
Returns: `answer`, `sources` (vector + graph citations), `intent`, `entities`, `pii_redacted`, `tool_calls`, `latency_ms`

### `POST /api/ingest/directory`
CDC-aware dual-sink ingestion. Returns: `vector_chunks_added`, `graph_entities_added`, `graph_relationships_added`

### `GET /health`
Returns status of ChromaDB, Neo4j, LLM.

---

## Free Stack Summary

| Component | Technology | Cost |
|---|---|---|
| LLM | Mistral 7B via Ollama | Free (local) |
| Embeddings | BAAI/bge-small-en-v1.5 | Free (local) |
| Vector DB | ChromaDB | Free (open source) |
| Knowledge Graph | Neo4j Community | Free (open source) |
| PII guardrail | Regex (13 patterns) | Free |
| Monitoring | LangSmith free tier | Free (5000 traces/month) |

---

## License

MIT © Shivakumar
