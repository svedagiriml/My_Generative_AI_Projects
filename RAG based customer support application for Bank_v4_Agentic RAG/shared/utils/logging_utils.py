"""shared/utils/logging_utils.py"""
import json, logging, sys
from datetime import datetime
from pathlib import Path


def setup_logger(name: str, level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not logger.handlers:
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        logger.addHandler(h)
    return logger


class ChunkLogger:
    def __init__(self, log_file: str | Path):
        self.log_file = Path(log_file)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self._logger = setup_logger("chunk_logger")

    def log(self, query: str, vector_chunks=None, graph_results=None,
            session_id: str | None = None) -> None:
        record = {
            "ts": datetime.utcnow().isoformat(),
            "session_id": session_id,
            "query": query,
            "vector_chunks": [
                {"chunk_id": c.chunk_id, "source": c.source,
                 "score": round(c.score, 4), "snippet": c.content[:200]}
                for c in (vector_chunks or [])
            ],
            "graph_results": [
                {"entity": r.entity, "type": r.entity_type,
                 "relationships": len(r.relationships)}
                for r in (graph_results or [])
            ],
        }
        with self.log_file.open("a") as f:
            f.write(json.dumps(record) + "\n")
