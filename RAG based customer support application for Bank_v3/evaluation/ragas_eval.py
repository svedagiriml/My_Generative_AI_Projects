"""
evaluation/ragas_eval.py

RAGAS Evaluation Pipeline
==========================
RAGAS (Retrieval Augmented Generation Assessment) evaluates a RAG system
on four key metrics without needing ground-truth labels for most:

  ┌─────────────────────┬────────────────────────────────────────────────────┐
  │ Metric              │ What it measures                                   │
  ├─────────────────────┼────────────────────────────────────────────────────┤
  │ faithfulness        │ Is the answer factually grounded in the context?   │
  │ answer_relevancy    │ Does the answer actually address the question?      │
  │ context_precision   │ Are the retrieved chunks relevant to the question? │
  │ context_recall      │ Were all relevant facts retrieved? (needs GT)       │
  └─────────────────────┴────────────────────────────────────────────────────┘

Data sources for evaluation:
  1. Live: send questions to the running gateway and collect answers + chunks
  2. Logged: read from data/logs/retrieved_chunks.jsonl (chunk_logger output)
  3. Static: a pre-built YAML/JSON eval dataset

Usage:
  python evaluation/ragas_eval.py --source live --questions evaluation/eval_questions.yaml
  python evaluation/ragas_eval.py --source logged
"""
import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

import httpx
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config.settings import get_settings
from shared.utils.logging_utils import setup_logger

logger = setup_logger("ragas_eval")
settings = get_settings()


# ── Default evaluation questions (banking domain) ─────────────────────────────

DEFAULT_QUESTIONS = [
    {
        "question": "What is the maximum tenure for a home loan?",
        "ground_truth": "The maximum tenure for a home loan is typically 30 years.",
    },
    {
        "question": "What is the minimum CIBIL score required for a personal loan?",
        "ground_truth": "Most banks require a minimum CIBIL score of 700–750 for personal loans.",
    },
    {
        "question": "What documents are needed to apply for a car loan?",
        "ground_truth": "Documents typically include ID proof, address proof, income proof (salary slips or ITR), and vehicle quotation.",
    },
    {
        "question": "Can I foreclose my home loan before tenure?",
        "ground_truth": "Yes, home loans can be foreclosed. RBI guidelines prohibit prepayment penalties on floating-rate home loans.",
    },
    {
        "question": "What is the processing fee for a personal loan?",
        "ground_truth": "Processing fees typically range from 1% to 3% of the loan amount.",
    },
]


# ── Collect answers from the live gateway ─────────────────────────────────────

async def collect_from_gateway(questions: list[dict]) -> list[dict]:
    """Query the running gateway for each question and collect answers + contexts."""
    samples = []
    async with httpx.AsyncClient(timeout=60) as client:
        for item in questions:
            q = item["question"]
            logger.info(f"Querying gateway: {q[:60]!r}")
            try:
                resp = await client.post(
                    f"{settings.retriever_url.replace('8001', '8000')}/api/chat",
                    json={"question": q},
                )
                data = resp.json()
                answer = data.get("answer", "")
                contexts = [c["content"] for c in data.get("sources", [])]
            except Exception as e:
                logger.error(f"Gateway call failed: {e}")
                answer = ""
                contexts = []

            samples.append({
                "question": q,
                "answer": answer,
                "contexts": contexts,
                "ground_truth": item.get("ground_truth", ""),
            })
    return samples


# ── Collect from logged chunks ─────────────────────────────────────────────────

def collect_from_logs(log_file: str | Path) -> list[dict]:
    """Load query+chunks from the chunk logger JSONL file."""
    log_file = Path(log_file)
    if not log_file.exists():
        logger.error(f"Log file not found: {log_file}")
        return []

    samples = []
    with log_file.open() as f:
        for line in f:
            try:
                record = json.loads(line)
                samples.append({
                    "question": record["query"],
                    "answer": "",           # no answer logged; use for context_precision only
                    "contexts": [c["snippet"] for c in record.get("chunks", [])],
                    "ground_truth": "",
                })
            except Exception:
                continue
    logger.info(f"Loaded {len(samples)} samples from log file")
    return samples


# ── Run RAGAS ─────────────────────────────────────────────────────────────────

def run_ragas(samples: list[dict], output_dir: Path) -> dict:
    """Run RAGAS evaluation and save results."""
    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.metrics import (
            faithfulness,
            answer_relevancy,
            context_precision,
            context_recall,
        )
    except ImportError:
        logger.error(
            "RAGAS not installed. Run: pip install ragas datasets"
        )
        return {}

    # Filter out samples with empty answers for answer-based metrics
    full_samples = [s for s in samples if s["answer"] and s["ground_truth"]]
    context_only_samples = [s for s in samples if s["contexts"]]

    if not context_only_samples:
        logger.error("No samples with contexts to evaluate.")
        return {}

    logger.info(f"Running RAGAS on {len(full_samples)} full samples, "
                f"{len(context_only_samples)} context-only samples")

    # Context precision doesn't need ground truth or answer
    context_dataset = Dataset.from_list([
        {"question": s["question"], "contexts": s["contexts"], "answer": s.get("answer", " ")}
        for s in context_only_samples
    ])

    metrics_context = [context_precision]
    results_context = evaluate(context_dataset, metrics=metrics_context)

    # Full evaluation (faithfulness, relevancy, recall) needs answer + ground truth
    full_results = {}
    if full_samples:
        full_dataset = Dataset.from_list([
            {
                "question": s["question"],
                "answer": s["answer"],
                "contexts": s["contexts"],
                "ground_truth": s["ground_truth"],
            }
            for s in full_samples
        ])
        full_results = evaluate(
            full_dataset,
            metrics=[faithfulness, answer_relevancy, context_recall],
        )

    # Merge results
    combined = {
        "context_precision": float(results_context["context_precision"]),
        **{k: float(v) for k, v in full_results.items() if isinstance(v, (int, float))},
        "n_samples_context": len(context_only_samples),
        "n_samples_full": len(full_samples),
        "evaluated_at": datetime.utcnow().isoformat(),
    }

    # Save
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    out_file = output_dir / f"ragas_results_{ts}.json"
    with out_file.open("w") as f:
        json.dump(combined, f, indent=2)

    logger.info(f"RAGAS results saved to {out_file}")
    logger.info("=" * 50)
    for k, v in combined.items():
        if isinstance(v, float):
            logger.info(f"  {k:30s}: {v:.4f}")
    logger.info("=" * 50)

    return combined


# ── CLI ───────────────────────────────────────────────────────────────────────

async def main():
    parser = argparse.ArgumentParser(description="Run RAGAS evaluation on BankRAG")
    parser.add_argument(
        "--source",
        choices=["live", "logged"],
        default="live",
        help="Data source: 'live' (query gateway) or 'logged' (read chunk logs)",
    )
    parser.add_argument(
        "--questions",
        type=str,
        default=None,
        help="Path to YAML file with questions (format: [{question, ground_truth}])",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="./evaluation/results",
        help="Directory to save evaluation results",
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir)

    if args.source == "logged":
        samples = collect_from_logs(settings.chunk_log_file)
    else:
        if args.questions:
            with open(args.questions) as f:
                questions = yaml.safe_load(f)
        else:
            questions = DEFAULT_QUESTIONS
        samples = await collect_from_gateway(questions)

    if not samples:
        logger.error("No samples collected. Aborting.")
        sys.exit(1)

    run_ragas(samples, output_dir)


if __name__ == "__main__":
    asyncio.run(main())
