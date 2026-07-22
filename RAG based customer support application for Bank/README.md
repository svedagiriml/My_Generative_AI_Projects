# 🏦 BankRAG — AI-Powered Loan Support Chatbot

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-green.svg)](https://fastapi.tiangolo.com)
[![LangChain](https://img.shields.io/badge/LangChain-0.2-yellow.svg)](https://langchain.com)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-0.5-purple.svg)](https://trychroma.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-lightgrey.svg)](LICENSE)

A production-grade **Retrieval-Augmented Generation (RAG)** system that answers customer queries about retail banking loan products — home loans, personal loans, car loans, and more — by grounding every response in your bank's official PDF documentation.

---

## 🎯 Problem Statement

Bank customer support agents are overwhelmed with repetitive queries about loan eligibility, interest rates, documentation, and repayment. Generic LLMs hallucinate financial details. **BankRAG** solves this by:

1. Ingesting your bank's official PDF product guides into a vector database
2. Retrieving the most semantically relevant chunks for each customer query
3. Generating grounded, citation-backed answers using an LLM

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        INGESTION PIPELINE                       │
│                                                                 │
│  PDF Files → PyPDFLoader → RecursiveTextSplitter → OpenAI      │
│              (data/pdfs/)   (800 char chunks,        Embeddings │
│                              150 overlap)              ↓        │
│                                                   ChromaDB      │
│                                                 (persisted on   │
│                                                    disk)        │
└─────────────────────────────────────────────────────────────────┘
         │
         ▼ (vector store ready)
┌─────────────────────────────────────────────────────────────────┐
│                         QUERY PIPELINE                          │
│                                                                 │
│  Customer      FastAPI     Embed query   ChromaDB    Banking    │
│  Question  →   /api/chat → (OpenAI)  →  top-K    →  Prompt  →  │
│                                         retrieval    Template   │
│                                                        ↓        │
│                                                   GPT-3.5/4o   │
│                                                        ↓        │
│  Answer + Source Citations ←───────────────────────────────────┘
└─────────────────────────────────────────────────────────────────┘
```

---

## 📂 Project Structure

```
bankrag/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app + CORS + lifespan
│   │   ├── config.py            # Pydantic settings from .env
│   │   ├── routes/
│   │   │   ├── chat.py          # POST /api/chat
│   │   │   └── ingest.py        # POST /api/ingest
│   │   ├── services/
│   │   │   ├── pdf_loader.py    # PDF parsing + chunking
│   │   │   ├── embeddings.py    # OpenAI or local HuggingFace
│   │   │   ├── vector_store.py  # ChromaDB CRUD
│   │   │   └── rag_chain.py     # RAG pipeline + prompt
│   │   └── models/
│   │       └── schemas.py       # Pydantic request/response
│   ├── data/pdfs/               # ← Place your PDFs here
│   ├── chroma_db/               # Auto-created vector store
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   └── index.html               # Single-file chat UI (no build step)
├── scripts/
│   └── ingest_pdfs.py           # CLI ingestion tool
├── tests/
│   └── test_rag_chain.py
├── Dockerfile
├── docker-compose.yml
└── README.md
```

---

## 🚀 Quick Start

### Prerequisites
- Python 3.11+
- An [OpenAI API key](https://platform.openai.com/api-keys) *(or use local embeddings — see below)*

### 1. Clone & Install

```bash
git clone https://github.com/YOUR_USERNAME/bankrag.git
cd bankrag/backend

python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env
# Edit .env and add your OPENAI_API_KEY
```

### 3. Add PDF Knowledge Base

Place your loan product PDFs in `backend/data/pdfs/`. See the [Data Sources](#-data-sources) section for free PDFs.

### 4. Ingest PDFs

```bash
cd ..   # back to project root
python scripts/ingest_pdfs.py
```

### 5. Start the API

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

Visit:
- **API Docs**: http://localhost:8000/docs
- **Health**: http://localhost:8000/health

### 6. Open the Chat UI

Simply open `frontend/index.html` in your browser — no build step required.

---

## 🐳 Docker

```bash
# Copy and fill in your .env
cp backend/.env.example backend/.env

# Build & run everything
docker-compose up --build
```

- Chat UI: http://localhost:3000
- API: http://localhost:8000/docs

---

## 📄 Data Sources

The following **free, publicly available** documents make an excellent knowledge base:

| Document | Source |
|---|---|
| RBI Master Direction on Loans & Advances | [rbi.org.in](https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx) |
| NHB Housing Finance Guidelines | [nhb.org.in](https://nhb.org.in) |
| CFPB Home Loan Consumer Guide | [consumerfinance.gov](https://www.consumerfinance.gov/consumer-tools/mortgages/) |
| SBI Home Loan Brochure | [sbi.co.in](https://sbi.co.in) |
| HDFC Personal Loan Product Sheet | Bank website |

> For a quick demo, you can generate synthetic loan FAQ documents using any LLM.

---

## 🔌 API Reference

### `POST /api/chat`

```json
// Request
{
  "question": "What is the maximum home loan tenure?",
  "top_k": 5
}

// Response
{
  "answer": "The maximum tenure for a home loan is typically 30 years, subject to the borrower's age at loan maturity not exceeding 70 years.",
  "sources": [
    {
      "content": "Home loans are offered for a maximum tenure of 30 years...",
      "source": "home_loan_guide.pdf",
      "page": 4,
      "score": 0.89
    }
  ]
}
```

### `POST /api/ingest`

Upload PDFs directly via the API (multipart/form-data).

```bash
curl -X POST http://localhost:8000/api/ingest \
  -F "files=@home_loan_guide.pdf" \
  -F "files=@personal_loan_faq.pdf"
```

### `POST /api/ingest/directory`

Ingest all PDFs already in `data/pdfs/`.

### `GET /health`

Returns vector store chunk count, embedding provider, and LLM model.

---

## ⚙️ Configuration

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | — | Required for OpenAI provider |
| `OPENAI_MODEL` | `gpt-3.5-turbo` | LLM model |
| `EMBEDDING_PROVIDER` | `openai` | `openai` or `local` |
| `LOCAL_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Used when provider=local |
| `CHUNK_SIZE` | `800` | Characters per chunk |
| `CHUNK_OVERLAP` | `150` | Overlap between chunks |
| `TOP_K_RETRIEVAL` | `5` | Chunks retrieved per query |

### Free / No API Key Mode

Set `EMBEDDING_PROVIDER=local` in `.env` to use a local HuggingFace embedding model. You can also swap the LLM with [Ollama](https://ollama.ai) for a fully local setup.

---

## 🧪 Testing

```bash
cd backend
pytest ../tests/ -v
```

---

## 🛣️ Roadmap

- [ ] Conversation memory (multi-turn chat history)
- [ ] Hybrid search (BM25 + vector)
- [ ] Re-ranking with cross-encoder
- [ ] Metadata filtering (query by loan type)
- [ ] Evaluation with RAGAS framework
- [ ] Streaming responses (SSE)
- [ ] Admin panel for PDF management
- [ ] React frontend

---

## 🏆 Key Design Decisions

| Decision | Rationale |
|---|---|
| **ChromaDB** | Zero-infra vector store; persists to disk, ideal for portfolio projects |
| **RecursiveCharacterTextSplitter** | Respects sentence boundaries; better retrieval quality than fixed splits |
| **Low temperature (0.1)** | Banking domain requires factual, consistent answers |
| **Source citations in response** | Builds trust; lets users verify against source PDF |
| **Dual embedding provider** | OpenAI for quality; local HuggingFace for zero-cost demos |

---

## 📝 License

MIT © Shivakumar
