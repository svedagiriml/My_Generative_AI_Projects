# 🏦 BankRAG v3 — Production RAG on GKE with CI/CD

[![CI](https://github.com/YOUR_USERNAME/bankrag/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR_USERNAME/bankrag/actions/workflows/ci.yml)
[![CD](https://github.com/YOUR_USERNAME/bankrag/actions/workflows/cd.yml/badge.svg)](https://github.com/YOUR_USERNAME/bankrag/actions/workflows/cd.yml)
[![Terraform](https://github.com/YOUR_USERNAME/bankrag/actions/workflows/terraform.yml/badge.svg)](https://github.com/YOUR_USERNAME/bankrag/actions/workflows/terraform.yml)
[![GKE](https://img.shields.io/badge/GKE-Autopilot-blue)](https://cloud.google.com/kubernetes-engine)
[![License: MIT](https://img.shields.io/badge/License-MIT-lightgrey.svg)](LICENSE)

A production-grade **Retrieval-Augmented Generation (RAG)** system for retail bank customer support, deployed on **Google Kubernetes Engine (GKE)** with full CI/CD via **GitHub Actions** and infrastructure-as-code via **Terraform**. 100% free LLM and embeddings (Ollama + HuggingFace).

---

## 📋 Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Project Folder Structure](#project-folder-structure)
3. [Why Kubernetes?](#why-kubernetes)
4. [Deployment Model Decision: Serverless vs Containers vs VMs](#deployment-model-decision)
5. [Scalability, Latency & Performance](#scalability-latency--performance)
6. [Memory & Context / Token Management](#memory--context--token-management)
7. [CI/CD Pipeline](#cicd-pipeline)
8. [Terraform Infrastructure](#terraform-infrastructure)
9. [Kubernetes Manifests & Kustomize](#kubernetes-manifests--kustomize)
10. [Quick Start — Local](#quick-start--local)
11. [Quick Start — GKE](#quick-start--gke)
12. [Secrets Management](#secrets-management)
13. [Monitoring & Observability](#monitoring--observability)

---

## Architecture Overview

```
                         ┌──────────────────────────────────────┐
                         │         GitHub Repository            │
                         │  push → CI → build → CD → GKE       │
                         └──────────────────┬───────────────────┘
                                            │
              ┌─────────────────────────────▼──────────────────────────────┐
              │                  GitHub Actions                             │
              │  ci.yml: lint → test → docker build → push to AR           │
              │  cd.yml: kustomize → kubectl apply → smoke test             │
              │  terraform.yml: plan → apply (dev auto, prod manual)        │
              └──────────────────────────────┬─────────────────────────────┘
                                             │
              ┌──────────────────────────────▼─────────────────────────────┐
              │           Google Cloud Platform                             │
              │                                                             │
              │  ┌─────────────────┐    ┌──────────────────────────────┐  │
              │  │ Artifact Registry│    │  GKE Autopilot Cluster       │  │
              │  │  (Docker images) │    │                              │  │
              │  └────────┬────────┘    │  namespace: bankrag-prod      │  │
              │           │ pull        │                              │  │
              │           │             │  ┌──────────┐  ┌──────────┐ │  │
              │           └─────────────►  │ Gateway  │  │Retriever │ │  │
              │                         │  │  :8000   │  │  :8001   │ │  │
              │  ┌─────────────────┐    │  │  2 pods  │  │  2 pods  │ │  │
              │  │ Secret Manager  │    │  └────┬─────┘  └────┬─────┘ │  │
              │  │ (API keys, URLs) ├────►       │              │       │  │
              │  └─────────────────┘    │  ┌────▼──────────────▼────┐ │  │
              │                         │  │   ChromaDB PVC (10Gi)  │ │  │
              │  ┌─────────────────┐    │  └────────────────────────┘ │  │
              │  │ Cloud Storage   │    │                              │  │
              │  │ (Terraform state│    │  ┌──────────┐  ┌──────────┐ │  │
              │  │  + TF backend)  │    │  │Generator │  │Guardrail │ │  │
              │  └─────────────────┘    │  │+Ollama   │  │  :8003   │ │  │
              │                         │  │sidecar   │  │  2 pods  │ │  │
              │  ┌─────────────────┐    │  └──────────┘  └──────────┘ │  │
              │  │ Cloud Monitoring│    │                              │  │
              │  │ + GKE Managed   │    │  ┌──────────┐               │  │
              │  │   Prometheus    ├────►  │Ingestion │               │  │
              │  └─────────────────┘    │  │  :8004   │               │  │
              │                         │  └──────────┘               │  │
              └─────────────────────────┴──────────────────────────────────┘
```

---

## Project Folder Structure

```
bankrag_v3/
│
├── .github/
│   └── workflows/
│       ├── ci.yml             # lint → test → docker build → push to Artifact Registry
│       ├── cd.yml             # kustomize render → kubectl apply → smoke test
│       └── terraform.yml      # plan (PR) / apply (merge) / destroy (manual)
│
├── terraform/
│   ├── modules/
│   │   ├── vpc/               # VPC, subnets, Cloud NAT, firewalls
│   │   ├── gke/               # GKE Autopilot cluster, Workload Identity SA
│   │   ├── artifact-registry/ # Docker image registry with cleanup policies
│   │   └── secret-manager/    # Secrets for LangSmith, Ollama URL
│   └── environments/
│       ├── dev/               # Dev: smaller nodes, no deletion protection
│       └── prod/              # Prod: STABLE channel, deletion protection ON
│
├── k8s/
│   ├── base/                  # Environment-agnostic Kubernetes manifests
│   │   ├── shared/
│   │   │   ├── namespace.yaml # Namespace + ServiceAccount + ConfigMap
│   │   │   └── storage.yaml   # PVCs: chroma (10Gi), pdfs (5Gi), logs (2Gi)
│   │   ├── gateway/           # Deployment + Service + Ingress + HPA
│   │   ├── retriever/         # Deployment + Service + HPA
│   │   ├── generator/         # Deployment + Service (Ollama sidecar)
│   │   ├── guardrail/         # Deployment + Service + HPA
│   │   ├── ingestion/         # Deployment + Service
│   │   └── kustomization.yaml
│   └── overlays/
│       ├── dev/               # Patch: 1 replica each, dev namespace
│       └── prod/              # Full replicas, prod namespace, prod image tags
│
├── services/                  # FastAPI microservices (same as v2)
│   ├── gateway/main.py        # :8000 — orchestrator
│   ├── retriever/main.py      # :8001 — embed + ChromaDB search
│   ├── generator/main.py      # :8002 — Ollama LLM call
│   ├── guardrail/main.py      # :8003 — PII redaction
│   └── ingestion/             # :8004 — CDC-aware PDF ingest
│       ├── main.py
│       ├── chunker.py
│       └── cdc.py
│
├── shared/                    # Code shared across services
│   ├── config/settings.py
│   ├── models/schemas.py
│   └── utils/
│       ├── vector_store.py
│       └── logging_utils.py
│
├── docker/
│   ├── Dockerfile.gateway
│   ├── Dockerfile.retriever   # bakes BAAI/bge model into image
│   ├── Dockerfile.generator
│   ├── Dockerfile.guardrail   # minimal image — only regex deps
│   └── Dockerfile.ingestion   # includes poppler for PDF
│
├── evaluation/
│   ├── ragas_eval.py
│   └── eval_questions.yaml
│
├── monitoring/
│   └── alerts.yaml            # Cloud Monitoring alert policies
│
├── scripts/
│   ├── setup_gcp.sh           # one-time GCP bootstrap
│   ├── start_all.sh           # local dev (no Docker)
│   └── stop_all.sh
│
├── tests/
│   └── unit/
│       ├── test_guardrail.py
│       └── test_cdc.py
│
├── frontend/index.html
├── docker-compose.yml         # local development only
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

---

## Why Kubernetes?

The short answer: **yes, Kubernetes (GKE) is the right choice here**, and here's why.

### The problem with simpler options

**Cloud Run (serverless containers)** — our first consideration — has a critical mismatch with BankRAG's architecture:

- The **Retriever** service must load a 130MB HuggingFace embedding model AND open a ChromaDB index into memory on every cold start. Cold starts would take 30–60 seconds, making the system unusable under intermittent traffic.
- The **Generator** service runs an Ollama LLM sidecar. Ollama cannot share a process with a Cloud Run instance — it needs to be co-located in the same pod.
- ChromaDB requires a persistent file-system volume. Cloud Run has ephemeral storage only.

**Compute Engine VMs** — the original approach for locally-hosted LLMs — works but creates operational toil: you manage OS patches, node failures, scaling logic, and rolling deployments manually.

### Why GKE Autopilot specifically

GKE Autopilot gives us the orchestration benefits of Kubernetes without managing node pools:

| Concern | How GKE solves it |
|---|---|
| 5 different services with different resource needs | Each Deployment gets its own CPU/memory requests/limits |
| Embedding model warm-up (60s cold start) | `readinessProbe.initialDelaySeconds: 60` — no traffic until ready |
| Ollama needs to live next to Generator | Sidecar container pattern in the same Pod |
| ChromaDB needs shared persistent storage | PersistentVolumeClaim mounted to both Ingestion (RW) and Retriever (RO) |
| Handle traffic spikes | HorizontalPodAutoscaler on Gateway, Retriever, Guardrail |
| Zero-downtime deploys | Rolling update strategy (default in K8s) |
| Dev/Prod environment parity | Kustomize overlays — same base manifests, different image tags and replica counts |
| Service discovery | Kubernetes ClusterIP Services — `http://bankrag-retriever:8001` just works |

---

## Deployment Model Decision

### Service-by-service analysis

```
┌────────────────┬────────────────────┬──────────────────────────────────────────┐
│ Service        │ Chosen approach    │ Reason                                   │
├────────────────┼────────────────────┼──────────────────────────────────────────┤
│ Gateway        │ GKE — 2 pods, HPA  │ Stateless HTTP router. Scales linearly   │
│                │ up to 10           │ with request volume. CPU-only.           │
├────────────────┼────────────────────┼──────────────────────────────────────────┤
│ Retriever      │ GKE — 2 pods, HPA  │ Loads 130MB BGE model + opens ChromaDB  │
│                │ up to 6            │ index. Needs persistent volume (RO).     │
│                │                    │ 60s warm-up → Cloud Run impossible.      │
├────────────────┼────────────────────┼──────────────────────────────────────────┤
│ Generator      │ GKE — 1 pod        │ Ollama sidecar requires co-location.     │
│ + Ollama       │ (scale manually    │ Memory-heavy (6–8GB for Mistral 7B).     │
│ sidecar        │ for GPU pools)     │ One Ollama per pod = no shared state.    │
├────────────────┼────────────────────┼──────────────────────────────────────────┤
│ Guardrail      │ GKE — 2 pods, HPA  │ Pure regex — CPU-light, stateless.       │
│                │ up to 20           │ Fastest autoscaler in the system.        │
├────────────────┼────────────────────┼──────────────────────────────────────────┤
│ Ingestion      │ GKE — 1 pod        │ Batch workload. Writes to ChromaDB PVC.  │
│                │ (no HPA)           │ Only one writer at a time (PVC RWO).     │
└────────────────┴────────────────────┴──────────────────────────────────────────┘
```

### Why NOT serverless (Cloud Run)?

| Requirement | Cloud Run | GKE |
|---|---|---|
| Persistent filesystem (ChromaDB) | ❌ ephemeral only | ✅ PVC |
| 130MB model in memory across requests | ❌ cold-start 30–60s | ✅ warm pod |
| Ollama sidecar process | ❌ single container | ✅ multi-container pod |
| Predictable P95 latency < 5s | ❌ cold starts blow budget | ✅ always-warm |

### Why NOT VMs (Compute Engine)?

| Concern | VMs | GKE |
|---|---|---|
| Rolling deployments | Manual scripts | Built-in |
| Health checks + restart | Manual systemd | Built-in |
| Horizontal scaling | Custom autoscaler | HPA |
| Resource isolation | Per-VM | Per-container |
| Cost at idle | Fixed (VM always on) | Autopilot: per-pod |

**Conclusion**: GKE Autopilot with per-service Deployments is the optimal choice for BankRAG's mix of stateful (Retriever/Ingestion), compute-heavy (Generator), and lightweight (Gateway/Guardrail) services.

---

## Scalability, Latency & Performance

### End-to-end latency budget (P95 target: 5 seconds)

```
User request
  │
  ├─ Gateway routing          ~5ms
  ├─ Retriever
  │   ├─ Query embedding       ~80ms   (BGE-small on CPU)
  │   └─ ChromaDB cosine search ~20ms  (top-5, 10K chunks)
  ├─ Generator (Ollama Mistral 7B)
  │   ├─ Prompt assembly        ~5ms
  │   └─ LLM inference        ~2000–4000ms  (CPU; ~200ms GPU)
  └─ Guardrail regex           ~2ms
  ─────────────────────────────────────
  Total P95 (CPU)            ~2500–4500ms  ✅ within 5s budget
  Total P95 (GPU T4)          ~500–1000ms  ✅ well within budget
```

### Horizontal scaling per service

| Service | Scaling metric | Min→Max replicas | Scale trigger |
|---|---|---|---|
| Gateway | CPU | 2→10 | 60% CPU |
| Retriever | CPU | 2→6 | 70% CPU |
| Guardrail | CPU | 2→20 | 50% CPU |
| Generator | Manual / GPU pool | 1→N | Cost decision |
| Ingestion | None (batch) | 1 | — |

### ChromaDB performance

ChromaDB with HNSW index scales to ~1M vectors with sub-50ms query time. For BankRAG's typical knowledge base (50–200 PDFs → 5K–50K chunks), query time stays under 20ms. If scale exceeds this, migrate to a managed vector DB: **Vertex AI Vector Search** (GCP-native, fully managed).

### Embedding throughput

`BAAI/bge-small-en-v1.5` on 2 vCPU:
- Query embedding: ~80ms per query
- Batch ingestion: ~50 embeddings/second
- 200 PDFs × ~100 chunks = 20,000 chunks → ~400 seconds one-time ingestion

---

## Memory & Context / Token Management

### Per-service memory profile

```
┌──────────────┬───────────────────────────────────────────────────────────┐
│ Service      │ Memory breakdown                                          │
├──────────────┼───────────────────────────────────────────────────────────┤
│ Retriever    │ BGE-small model:     ~90MB                                │
│              │ ChromaDB HNSW index: ~50MB per 10K chunks                 │
│              │ Python overhead:     ~150MB                               │
│              │ K8s request:         1Gi / limit: 2Gi                     │
├──────────────┼───────────────────────────────────────────────────────────┤
│ Generator    │ Ollama process:      ~5.5GB (Mistral 7B, 4-bit quant)     │
│ (Ollama)     │ Generator FastAPI:   ~150MB                               │
│              │ K8s request:         6Gi / limit: 8Gi                     │
├──────────────┼───────────────────────────────────────────────────────────┤
│ Gateway      │ Pure Python async:   ~150MB                               │
│              │ K8s request:         256Mi / limit: 512Mi                 │
├──────────────┼───────────────────────────────────────────────────────────┤
│ Guardrail    │ Compiled regex only: ~50MB                                │
│              │ K8s request:         128Mi / limit: 256Mi                 │
└──────────────┴───────────────────────────────────────────────────────────┘
```

### Context window & token management

Mistral 7B has a **32,768 token** context window. Our RAG prompt uses it as follows:

```
System prompt + instructions:   ~200 tokens   (fixed)
Retrieved chunks (top-5):
  Paragraphs (avg 300 chars):   ~400 tokens × 5 = ~2000 tokens
  Tables (avg 600 chars):       ~800 tokens × 1 = ~800 tokens  (if retrieved)
  Total context budget:         ~2800 tokens  (well within 32K)
Customer question:              ~50 tokens
Generated answer:               ~200 tokens (max_tokens=1024 cap)
──────────────────────────────────────────
Total per request:              ~3250 tokens  (10% of context window)
```

**Token budget controls** in `shared/config/settings.py`:
- `TOP_K_RETRIEVAL = 5` — never more than 5 chunks → bounded context
- `MAX_CHUNK_CHARS = 1500` → ~375 tokens per chunk max
- `LLM_MAX_TOKENS = 1024` — hard cap on answer length
- `RETRIEVAL_SCORE_THRESHOLD = 0.30` — low-relevance chunks filtered out before reaching LLM

**Why this matters**: A RAG pipeline that returns 20 chunks × 1500 chars would hit ~7500 tokens of context, increasing inference time by 3–4× and degrading answer coherence. The 5-chunk ceiling keeps latency predictable.

### Quantisation strategy for Ollama

Ollama automatically applies 4-bit quantisation (Q4_K_M) when loading Mistral 7B:

| Precision | VRAM needed | Inference speed (T4 GPU) |
|---|---|---|
| FP16 (full) | 14GB | Fast |
| Q4_K_M (4-bit) | 4.5GB | ~10% slower, quality preserved |
| Q2_K (2-bit) | 2.7GB | Noticeably degraded |

The default `Q4_K_M` is the best quality/memory tradeoff for banking-domain factual QA.

---

## CI/CD Pipeline

### Three workflows

```
┌─────────────────────────────────────────────────────────────────────────┐
│  ci.yml — Continuous Integration                                        │
│  Trigger: every push + every PR                                         │
│                                                                         │
│  lint → unit-tests → [on push only] docker build (matrix) → AR push    │
│                                                                         │
│  5 Docker images built in parallel via matrix strategy:                 │
│  gateway | retriever | generator | guardrail | ingestion                │
│  Tagged: <branch>-<short-sha>  AND  latest                              │
└─────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────┐
│  cd.yml — Continuous Deployment                                         │
│  Trigger: push to main (→ DEV auto) | workflow_dispatch (→ PROD manual) │
│                                                                         │
│  1. Authenticate to GCP                                                 │
│  2. Get GKE credentials                                                 │
│  3. kustomize edit set image <tag>  (for all 5 services)               │
│  4. kustomize build overlays/<env> | kubectl apply                      │
│  5. kubectl rollout status --timeout=300s                               │
│  6. Smoke test: curl /health, assert status == ok                       │
│                                                                         │
│  DEV: automatic on every merge to main                                  │
│  PROD: requires manual workflow_dispatch + GitHub environment approval  │
└─────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────┐
│  terraform.yml — Infrastructure as Code                                 │
│  Trigger: PR touching terraform/ (plan) | push to main (apply dev)     │
│           workflow_dispatch (plan/apply/destroy any env)                │
│                                                                         │
│  PR:     terraform plan → post plan diff as PR comment                  │
│  main:   terraform apply (dev, auto-approved)                           │
│  manual: choose env (dev/prod) + action (plan/apply/destroy)            │
└─────────────────────────────────────────────────────────────────────────┘
```

### Branch strategy

```
feature/* → PR → main (auto → DEV)
                      │
                      └── Manual workflow_dispatch → PROD
                           (requires environment protection: 2 reviewers)
```

### GitHub Environments setup

1. `dev` — no protection rules (auto-deploys)
2. `prod` — required reviewers: at least 1 senior reviewer must approve before PROD deploy runs

---

## Terraform Infrastructure

### What Terraform manages

| Resource | Module | Notes |
|---|---|---|
| VPC + Subnets | `modules/vpc` | Private subnets, Cloud NAT for outbound |
| GKE Autopilot | `modules/gke` | Workload Identity, managed Prometheus |
| Artifact Registry | `modules/artifact-registry` | Auto-cleanup old images |
| Secret Manager | `modules/secret-manager` | LangSmith key, Ollama URL |
| Service Accounts | inside `modules/gke` | Least-privilege roles |

### Remote state

Terraform state stored in GCS: `gs://<project>-bankrag-tfstate/bankrag/<env>/terraform.tfstate`

This is versioned and locked — safe for team use.

### One-time bootstrap

```bash
# Before running Terraform for the first time:
bash scripts/setup_gcp.sh my-gcp-project-id asia-south1

# This creates: GCS state bucket, CI/CD SA, enables APIs
# Then add the SA key to GitHub Secrets as GCP_SA_KEY
```

---

## Kubernetes Manifests & Kustomize

### Base vs Overlay pattern

```
k8s/base/          — environment-agnostic manifests
k8s/overlays/dev/  — patch: 1 replica, dev namespace, dev image tags
k8s/overlays/prod/ — full replicas, prod namespace, prod image tags
```

### Key design decisions in manifests

**Ollama as a sidecar (not a separate Deployment)**

The Generator and Ollama run in the same Pod so they communicate over localhost:11434. This eliminates network latency for LLM calls and avoids needing a separate Ollama Service. Each Generator pod has its own Ollama instance — no shared state, no bottleneck.

**PVC access modes**

- Ingestion mounts ChromaDB PVC with `readOnly: false` (writer)
- Retriever mounts the same PVC with `readOnly: true` (reader)
- Both can co-exist because ChromaDB uses file-based locking

**initContainer for model pre-pull**

The Generator pod uses an initContainer (`model-puller`) to run `ollama pull mistral` before the main containers start. This ensures the Generator is ready to serve requests as soon as the readiness probe passes.

---

## Quick Start — Local

```bash
git clone https://github.com/YOUR_USERNAME/bankrag.git
cd bankrag
cp .env.example .env
docker-compose up --build
# Add PDFs to data/pdfs/, then:
curl -X POST http://localhost:8004/ingest/directory
open frontend/index.html
```

---

## Quick Start — GKE

```bash
# 1. Bootstrap GCP (once)
bash scripts/setup_gcp.sh YOUR_PROJECT_ID asia-south1

# 2. Add GitHub Secrets (see script output for values)

# 3. Push to main — CI builds images, CD deploys to dev automatically

# 4. Provision infrastructure
# Go to GitHub → Actions → Terraform → Run workflow → dev → apply

# 5. Ingest PDFs into the cluster
kubectl exec -n bankrag-dev deploy/bankrag-ingestion -- \
  curl -X POST http://localhost:8004/ingest/directory

# 6. Get the gateway URL
kubectl get ingress bankrag-ingress -n bankrag-dev
```

---

## Secrets Management

Secrets never live in Git. They flow through:

```
GitHub Secrets (CI key)
       │
       ▼
GCP Secret Manager ← Terraform creates the secrets
       │
       ▼
Kubernetes pod (via Workload Identity — no SA key files in containers)
       │
       ▼
Environment variable in Python (pydantic-settings reads from env)
```

---

## Monitoring & Observability

| Layer | Tool | What's tracked |
|---|---|---|
| LLM traces | LangSmith (free tier) | Every prompt, answer, token count, latency |
| K8s metrics | GKE Managed Prometheus | Pod CPU, memory, restart counts |
| App logs | Cloud Logging (auto) | Structured logs from all services |
| Retrieval logs | JSONL file → PVC | chunk_id, score, source per query |
| Alerts | Cloud Monitoring | P95 latency > 5s, pod restarts > 3 |
| Evaluation | RAGAS | faithfulness, relevancy, precision, recall |

---

## License

MIT © Shivakumar
