# 🏦 BankRAG v2 — Microservices RAG System for Retail Banking

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-green.svg)](https://fastapi.tiangolo.com)
[![LangChain](https://img.shields.io/badge/LangChain-0.2-yellow.svg)](https://langchain.com)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-0.5-purple.svg)](https://trychroma.com)
[![Ollama](https://img.shields.io/badge/LLM-Ollama%20(Free)-orange.svg)](https://ollama.ai)
[![RAGAS](https://img.shields.io/badge/Eval-RAGAS-red.svg)](https://docs.ragas.io)
[![LangSmith](https://img.shields.io/badge/Monitoring-LangSmith-blueviolet.svg)](https://smith.langchain.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-lightgrey.svg)](LICENSE)

A production-grade **Retrieval-Augmented Generation (RAG)** system for retail bank customer support — built as a fully decoupled microservices architecture. Every component is independently deployable, observable, and **100% free to run** (local LLM + local embeddings, no paid API keys).

---

## 📋 Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Project Folder Structure](#project-folder-structure)
3. [Microservices](#microservices)
4. [Chunking Strategy — Structure-Aware Chunking](#chunking-strategy)
5. [Guardrail Service — PII Redaction](#guardrail-service)
6. [CDC — Incremental Ingestion](#cdc--change-data-capture)
7. [Evaluation with RAGAS](#evaluation-with-ragas)
8. [Model Monitoring with LangSmith](#model-monitoring-with-langsmith)
9. [Chunk Logging](#chunk-logging)
10. [Free Models Used](#free-models-used)
11. [Quick Start](#quick-start)
12. [API Reference](#api-reference)
13. [Data Sources](#data-sources)

---

## Architecture Overview

```
┌─────────────────── Customer ───────────────────────────────┐
│                      Frontend                              │
│               (frontend/index.html)                        │
└─────────────────────┬──────────────────────────────────────┘
                      │  POST /api/chat
                      ▼
┌─────────────────────────────────────────────────────────────┐
│               API Gateway  :8000                            │
│   Orchestrates the full pipeline; single external entry     │
└──────┬──────────────┬──────────────┬───────────────────────┘
       │              │              │
       ▼              ▼              ▼
┌──────────┐  ┌─────────────┐  ┌───────────────┐
│Retriever │  │  Generator  │  │   Guardrail   │
│  :8001   │  │   :8002     │  │    :8003      │
│          │  │             │  │               │
│ Embeds   │  │ Free Ollama │  │ Regex PII     │
│ query →  │  │ LLM         │  │ redaction on  │
│ ChromaDB │  │ (Mistral /  │  │ LLM output    │
│ search   │  │  LLaMA3)    │  │               │
└────┬─────┘  └─────────────┘  └───────────────┘
     │
     ▼
┌──────────────────────────────────────────────┐
│            Ingestion Service  :8004           │
│  PDF → Markdown → Structure-Aware Chunks →   │
│  ChromaDB   (CDC-aware incremental loading)  │
└──────────────────────────────────────────────┘
     │
     ▼
┌──────────────────────────────────────────────┐
│         ChromaDB  (persisted on disk)         │
│  BAAI/bge-small-en-v1.5 embeddings (FREE)    │
└──────────────────────────────────────────────┘
```

**Full query flow:**

```
User question
    → Gateway receives ChatRequest
    → Calls Retriever: embeds query, searches ChromaDB, logs chunks
    → Calls Generator: builds banking prompt + context, calls Ollama LLM
    → Calls Guardrail: scans LLM output for PII, redacts with regex
    → Returns ChatResponse with final answer + source citations + PII count
```

---

## Project Folder Structure

```
bankrag_v2/
│
├── services/                        # Five independent FastAPI microservices
│   ├── ingestion/
│   │   ├── main.py                  # Ingestion Service (:8004)
│   │   ├── chunker.py               # PDF→Markdown + structure-aware chunking
│   │   └── cdc.py                   # Change Data Capture (incremental loading)
│   │
│   ├── retriever/
│   │   └── main.py                  # Retriever Service (:8001)
│   │
│   ├── generator/
│   │   └── main.py                  # Generator Service (:8002) — free Ollama LLM
│   │
│   ├── guardrail/
│   │   └── main.py                  # Guardrail Service (:8003) — PII redaction
│   │
│   └── gateway/
│       └── main.py                  # API Gateway (:8000) — orchestrator
│
├── shared/                          # Code shared across all services
│   ├── config/
│   │   └── settings.py              # Centralised Pydantic settings (.env)
│   ├── models/
│   │   └── schemas.py               # Pydantic request/response schemas
│   └── utils/
│       ├── vector_store.py          # ChromaDB CRUD wrapper
│       └── logging_utils.py         # Logger setup + ChunkLogger (JSONL)
│
├── evaluation/
│   ├── ragas_eval.py                # RAGAS evaluation pipeline (4 metrics)
│   └── eval_questions.yaml          # Banking-domain Q&A evaluation set
│
├── frontend/
│   └── index.html                   # Single-file chat UI (no build step)
│
├── tests/
│   └── unit/
│       ├── test_guardrail.py        # PII pattern tests
│       └── test_cdc.py              # CDC state machine tests
│
├── scripts/
│   ├── start_all.sh                 # Launch all 5 services
│   └── stop_all.sh                  # Stop all services
│
├── docker/
│   └── Dockerfile.service           # Shared Dockerfile for all services
│
├── data/
│   ├── pdfs/                        # ← Place your PDF knowledge base here
│   ├── chroma_db/                   # Auto-created vector store (persisted)
│   └── logs/
│       └── retrieved_chunks.jsonl   # Chunk retrieval log (for RAGAS + debug)
│
├── notebooks/
│   └── (exploration notebooks)
│
├── requirements.txt
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

---

## Microservices

| Service | Port | Responsibility |
|---|---|---|
| **API Gateway** | 8000 | Single entry-point; orchestrates the retrieve→generate→guardrail pipeline |
| **Retriever** | 8001 | Embeds query with local BAAI/bge model; searches ChromaDB; logs chunks |
| **Generator** | 8002 | Builds banking prompt; calls free local Ollama LLM; returns raw answer |
| **Guardrail** | 8003 | Scans LLM output with regex PII patterns; redacts before returning to user |
| **Ingestion** | 8004 | CDC-aware PDF ingest; converts to Markdown; structure-aware chunking |

Each service has its own `/docs` Swagger UI and `/health` endpoint.

---

## Chunking Strategy

### Why Structure-Aware Chunking?

Standard fixed-size character splitters (e.g. `RecursiveCharacterTextSplitter`) slice text mechanically. A 800-character window might cut a table in half, or merge an "Interest Rates" heading with an unrelated "Eligibility" paragraph. This hurts retrieval precision because chunks lose their semantic identity.

Structure-aware chunking treats each **logical document unit as exactly one chunk**:

```
Heading block    → 1 chunk   (section anchor)
Paragraph block  → 1 chunk   (semantic prose unit)
Table block      → 1 chunk   (complete comparative data)
```

### Pipeline: PDF → Markdown → Blocks → Documents

```
PDF file
  │
  ▼  pdfplumber
Page text + table coordinates
  │
  ▼  pdf_page_to_markdown()
Markdown string per page
  (tables converted to pipe syntax | col | col |)
  │
  ▼  markdown_to_blocks()
List of StructuredBlocks:
  { type: "heading"|"paragraph"|"table",
    content: "...",
    section_heading: "Home Loan Features",   ← context from nearest heading
    page_num: 4,
    source_file: "hdfc_home_loan.pdf" }
  │
  ▼  split_long_paragraph()  (tables are NEVER split)
Final blocks (long paragraphs split at sentence boundaries with overlap)
  │
  ▼  block_to_document()
LangChain Documents with rich metadata → ChromaDB
```

### How Tables Are Handled

Tables are the most information-dense elements in banking PDFs (rate cards, fee schedules, eligibility matrices). The pipeline handles them specially:

**Step 1 — Extraction with pdfplumber**

`pdfplumber` detects table bounding boxes on each page and extracts structured row/cell data, handling merged cells and multi-line cells gracefully.

```python
tables = page.extract_tables()
# → [[ ["Feature", "Home Loan", "Personal Loan"],
#      ["Max Tenure", "30 years", "5 years"],
#      ["Interest Rate", "8.5%–9.5%", "10%–18%"] ]]
```

**Step 2 — Convert to Markdown pipe syntax**

Each table is converted to a Markdown pipe table so the LLM can read it as structured text:

```markdown
| Feature       | Home Loan   | Personal Loan |
| ------------- | ----------- | ------------- |
| Max Tenure    | 30 years    | 5 years       |
| Interest Rate | 8.5%–9.5%  | 10%–18%       |
```

**Step 3 — Table = ONE chunk, never split**

The entire table goes into a single `chunk_type="table"` chunk. This is enforced unconditionally — even a very large table (2000+ chars) is kept intact. Splitting a table would destroy the row↔column relationships the LLM needs to answer comparative questions like "What is the difference between home loan and personal loan tenure?"

**Step 4 — Section heading in metadata**

The nearest preceding heading (e.g. "Loan Comparison Matrix") is stored in `metadata["section_heading"]`. The retriever therefore surfaces the right table even when the query mentions only the heading, not the table content.

**Step 5 — Long paragraph splitting (NOT for tables)**

Only `paragraph` blocks that exceed `MAX_CHUNK_CHARS` (default: 1500) are split — at sentence boundaries with `CHUNK_OVERLAP_CHARS` (default: 100) of context carried forward. Tables bypass this step entirely.

---

## Guardrail Service

### What It Does

The Guardrail Service is the last stage before the LLM answer reaches the user. It scans the raw LLM output for PII and replaces each match with a typed placeholder before the API Gateway returns the response.

### Why It's Needed

LLMs occasionally "leak" information from the training corpus or hallucinate realistic-looking PII (account numbers, phone numbers, email addresses). In a banking context this is a compliance and trust risk. The guardrail is a fast, deterministic safety net.

### Implementation

Pure Python regex — no external API, no cost, sub-millisecond latency.

```
Input text → PII_PATTERNS (ordered list of compiled regex) → non-overlapping matches
→ Replace each match with <<TYPE_REDACTED>> → sanitised output
```

### PII Patterns Covered

| Type | Example | Replacement |
|---|---|---|
| Aadhaar | `1234 5678 9012` | `<<AADHAAR_REDACTED>>` |
| PAN Card | `ABCDE1234F` | `<<PAN_REDACTED>>` |
| Indian Mobile | `+91 9876543210` | `<<MOBILE_REDACTED>>` |
| Landline | `044-27654321` | `<<PHONE_REDACTED>>` |
| Email | `rajesh@bank.com` | `<<EMAIL_REDACTED>>` |
| Credit/Debit Card | `4111 1111 1111 1111` | `<<CARD_NUMBER_REDACTED>>` |
| Bank Account | `9876543210123` | `<<ACCOUNT_NUMBER_REDACTED>>` |
| IFSC Code | `HDFC0001234` | `<<IFSC_REDACTED>>` |
| Date of Birth | `15/08/1985` | `<<DOB_REDACTED>>` |
| Passport | `A1234567` | `<<PASSPORT_REDACTED>>` |
| Driving Licence | `TN-20-2015-1234567` | `<<DL_REDACTED>>` |
| IPv4 Address | `192.168.1.100` | `<<IP_ADDRESS_REDACTED>>` |
| Person Name | `Mr. Rajesh Kumar` | `<<NAME_REDACTED>>` |

### Pattern Ordering

Patterns are applied in **specificity-first order**: credit card numbers (16 digits, formatted) come before bank account numbers (9–18 digits), which come before raw digit runs. This prevents shorter patterns from "shadowing" longer ones mid-number.

### Overlap Handling

When two patterns match overlapping spans (rare but possible), only the first (highest-specificity) match is applied and the overlapping region is skipped.

---

## CDC — Change Data Capture

### What Is CDC Here?

CDC (Change Data Capture) in this context is **incremental PDF ingestion**. Instead of re-embedding the entire knowledge base every time you run ingestion, the system tracks which PDFs have already been processed and only processes what has changed.

### How It Works

The state is persisted in `data/cdc_state.json`:

```json
{
  "home_loan_guide.pdf": {
    "hash": "a3f1c7d2e9b4",
    "ingested_at": "2024-01-15T10:30:00",
    "size_bytes": 245760
  }
}
```

On every ingestion run, for each PDF in `data/pdfs/`:

```
Compute SHA-256 of file content → compare with stored hash

  Not in state?      → INGEST   (new file added to knowledge base)
  Hash matches?      → SKIP     (unchanged, no work done)
  Hash differs?      → RE-INGEST (updated PDF: delete old chunks, embed new)
```

### Re-Ingestion of Modified Files

When a PDF's hash changes (e.g. you replace the file with an updated version):
1. All existing ChromaDB chunks with `metadata["source"] == filename` are **deleted**
2. The new version is chunked and embedded from scratch
3. The CDC state is updated with the new hash

This ensures stale embedding vectors never pollute retrieval results.

### Benefits

- **Cost efficiency**: Embedding costs (compute/time) only apply to new/changed content
- **Idempotency**: Running ingestion twice on the same directory is safe — second run is a no-op
- **Audit trail**: `cdc_state.json` shows exactly what was ingested and when

---

## Evaluation with RAGAS

RAGAS evaluates the RAG pipeline on four metrics:

| Metric | Question answered | Needs ground truth? |
|---|---|---|
| **faithfulness** | Is the answer factually grounded in the retrieved context? | No |
| **answer_relevancy** | Does the answer actually address the question asked? | No |
| **context_precision** | Are the retrieved chunks relevant to the question? | No |
| **context_recall** | Were all relevant facts retrieved? | Yes |

### Running Evaluation

```bash
# Live evaluation — queries the running gateway
python evaluation/ragas_eval.py --source live \
    --questions evaluation/eval_questions.yaml \
    --output-dir evaluation/results

# From logs — uses already-logged query/chunk pairs
python evaluation/ragas_eval.py --source logged
```

Results are saved as `evaluation/results/ragas_results_YYYYMMDD_HHMMSS.json`.

---

## Model Monitoring with LangSmith

LangSmith provides a free-tier dashboard for tracing every LLM call: inputs, outputs, latency, token counts, and errors.

### Setup

1. Sign up at [smith.langchain.com](https://smith.langchain.com) (free tier available)
2. Copy your API key
3. Update `.env`:
   ```
   LANGCHAIN_TRACING_V2=true
   LANGCHAIN_API_KEY=lsv2_your_key_here
   LANGCHAIN_PROJECT=bankrag-v2
   ```
4. Restart services — all LLM calls in the Generator and Retriever services are now automatically traced

### What Gets Traced

- Every prompt sent to Ollama (with full context)
- LLM response + token usage
- Per-call latency
- Errors and retries
- You can tag runs by `session_id` for conversation-level analysis

---

## Chunk Logging

The Retriever Service logs every retrieval to `data/logs/retrieved_chunks.jsonl`:

```json
{
  "ts": "2024-01-15T10:31:05",
  "session_id": "user-abc",
  "query": "What is the maximum home loan tenure?",
  "top_k": 5,
  "chunks": [
    {
      "chunk_id": "a3f1c7d2",
      "source": "home_loan_guide.pdf",
      "page": 4,
      "chunk_type": "paragraph",
      "section_heading": "Loan Tenure",
      "score": 0.89,
      "snippet": "Home loans are offered for a maximum tenure of 30 years..."
    }
  ]
}
```

Uses:
- Feed directly to RAGAS for `context_precision` evaluation
- Debug retrieval failures (low scores, wrong source)
- Detect retrieval drift over time (scores degrading as knowledge base grows)

---

## Free Models Used

| Component | Model | Cost | Notes |
|---|---|---|---|
| **Embeddings** | `BAAI/bge-small-en-v1.5` | Free | Top-ranked on MTEB; runs on CPU |
| **LLM** | Mistral 7B (via Ollama) | Free | Runs locally; no API key |
| **LLM alternatives** | llama3, phi3, gemma2, qwen2 | Free | All available via `ollama pull` |
| **PII detection** | Regex (no model) | Free | Deterministic, sub-ms latency |
| **Monitoring** | LangSmith free tier | Free | 5000 traces/month |

**No OpenAI, no Cohere, no paid API required.**

---

## Quick Start

### Prerequisites

- Python 3.11+
- [Ollama](https://ollama.ai) installed and running

```bash
# 1. Install Ollama and pull a model
ollama pull mistral
ollama serve           # keep this running in a separate terminal
```

### Install

```bash
git clone https://github.com/YOUR_USERNAME/bankrag-v2.git
cd bankrag-v2
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### Add PDFs

Place your PDF knowledge base files in `data/pdfs/`. See [Data Sources](#data-sources).

### Start Services

```bash
# Option A: all services in one terminal (foreground)
bash scripts/start_all.sh

# Option B: each service separately
PYTHONPATH=. python -m services.ingestion.main  # port 8004
PYTHONPATH=. python -m services.retriever.main  # port 8001
PYTHONPATH=. python -m services.generator.main  # port 8002
PYTHONPATH=. python -m services.guardrail.main  # port 8003
PYTHONPATH=. python -m services.gateway.main    # port 8000

# Option C: Docker
docker-compose up --build
```

### Ingest PDFs

```bash
curl -X POST http://localhost:8004/ingest/directory
```

### Chat

Open `frontend/index.html` in your browser, or:

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the maximum home loan tenure?"}'
```

### Run Tests

```bash
pytest tests/unit/ -v
```

### Run RAGAS Evaluation

```bash
python evaluation/ragas_eval.py --source live
```

---

## API Reference

### `POST /api/chat` (Gateway)

```json
// Request
{ "question": "What documents are needed for a car loan?", "top_k": 5 }

// Response
{
  "answer": "To apply for a car loan you will need: identity proof, address proof...",
  "sources": [
    { "chunk_id": "a3f1c7", "source": "car_loan_guide.pdf", "page": 3,
      "chunk_type": "paragraph", "section_heading": "Documentation", "score": 0.87 }
  ],
  "pii_redacted": 0,
  "latency_ms": { "retrieval_ms": 45.2, "generation_ms": 1820.5, "guardrail_ms": 2.1 }
}
```

### `POST /retrieve` (Retriever)
### `POST /generate` (Generator)
### `POST /guardrail/sanitise` (Guardrail)
### `POST /ingest/directory` (Ingestion)
### `GET /health` (all services)

Full interactive docs at each service's `/docs` endpoint.

---

## Data Sources

| Document | Source |
|---|---|
| RBI Master Direction on Loans & Advances | [rbi.org.in](https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx) |
| NHB Housing Finance Guidelines | [nhb.org.in](https://nhb.org.in) |
| CFPB Home Loan Consumer Guide | [consumerfinance.gov](https://www.consumerfinance.gov/consumer-tools/mortgages/) |
| SBI Home / Car / Education Loan brochures | [sbi.co.in](https://sbi.co.in) |
| HDFC Personal Loan product sheet | Bank website |

---

## Roadmap

- [ ] Conversation memory (multi-turn history)
- [ ] Hybrid search (BM25 + vector)
- [ ] Re-ranking with cross-encoder model
- [ ] Metadata filtering (loan_type facet)
- [ ] Streaming responses (SSE)
- [ ] Admin dashboard for CDC status + chunk inspection
- [ ] Automated RAGAS regression in CI/CD

---

## License

MIT © Shivakumar
