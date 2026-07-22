"""
shared/utils/logging_utils.py
Structured logging setup + chunk-level query logging.
"""
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


def setup_logger(name: str, level: str = "INFO") -> logging.Logger:
    """Return a logger with a clean human-readable format."""
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        logger.addHandler(handler)

    return logger


class ChunkLogger:
    """
    Logs retrieved chunks for every query to a JSONL file.
    Each line is a JSON object:
      {
        "ts": "2024-...",
        "session_id": "...",
        "query": "...",
        "top_k": 5,
        "chunks": [{"chunk_id": ..., "source": ..., "score": ..., "snippet": ...}]
      }
    Useful for:
      - Offline RAGAS evaluation
      - Debugging retrieval quality
      - Monitoring retrieval drift over time
    """

    def __init__(self, log_file: str | Path):
        self.log_file = Path(log_file)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self._logger = setup_logger("chunk_logger")

    def log(
        self,
        query: str,
        chunks: list[Any],
        session_id: str | None = None,
    ) -> None:
        record = {
            "ts": datetime.utcnow().isoformat(),
            "session_id": session_id,
            "query": query,
            "top_k": len(chunks),
            "chunks": [
                {
                    "chunk_id": c.chunk_id,
                    "source": c.source,
                    "page": c.page,
                    "chunk_type": c.chunk_type,
                    "section_heading": c.section_heading,
                    "score": round(c.score, 4),
                    "snippet": c.content[:200],
                }
                for c in chunks
            ],
        }
        with self.log_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

        self._logger.debug(
            f"Logged {len(chunks)} chunks for query: {query[:60]!r}"
        )
