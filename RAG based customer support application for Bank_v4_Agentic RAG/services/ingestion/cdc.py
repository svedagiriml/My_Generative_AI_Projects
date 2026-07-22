"""
services/ingestion/cdc.py

Change Data Capture (CDC) for Incremental PDF Ingestion
=========================================================

What is CDC here?
-----------------
CDC tracks the state of every PDF file in the data directory by storing a
SHA-256 content hash + last-modified timestamp in a JSON state file
(data/cdc_state.json). On every ingestion run we compare:

  current_hash(file)  vs  stored_hash(file)

Decision table:
  ┌────────────────────┬──────────────┬─────────────────────────────┐
  │ File in state?     │ Hash match?  │ Action                      │
  ├────────────────────┼──────────────┼─────────────────────────────┤
  │ No                 │ N/A          │ INGEST  (new file)           │
  │ Yes                │ Yes          │ SKIP    (unchanged)          │
  │ Yes                │ No           │ RE-INGEST (file was updated) │
  └────────────────────┴──────────────┴─────────────────────────────┘

Re-ingesting an updated file:
  - Delete all existing ChromaDB chunks whose metadata["source"] == filename
  - Re-chunk and re-embed the new version

This means only changed/new PDFs incur embedding costs on each run.
"""
import hashlib
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Literal

from shared.config.settings import get_settings
from shared.utils.logging_utils import setup_logger

logger = setup_logger("cdc")
settings = get_settings()

CDCAction = Literal["ingest", "skip", "reingest"]


class CDCState:
    """Persistent state store mapping filename → {hash, ingested_at}."""

    def __init__(self, state_file: str | Path | None = None):
        self.state_file = Path(state_file or settings.cdc_state_file)
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self._state: dict = self._load()

    # ── Persistence ────────────────────────────────────────────────────────────

    def _load(self) -> dict:
        if self.state_file.exists():
            try:
                with self.state_file.open() as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"CDC state file corrupt, resetting: {e}")
        return {}

    def save(self) -> None:
        with self.state_file.open("w") as f:
            json.dump(self._state, f, indent=2)
        logger.debug(f"CDC state saved ({len(self._state)} files tracked)")

    # ── Hash ───────────────────────────────────────────────────────────────────

    @staticmethod
    def compute_hash(path: Path) -> str:
        """SHA-256 of file content (16-char prefix for readability)."""
        sha = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                sha.update(chunk)
        return sha.hexdigest()[:16]

    # ── Decision ───────────────────────────────────────────────────────────────

    def classify(self, pdf_path: Path) -> CDCAction:
        """Return what action to take for this PDF."""
        current_hash = self.compute_hash(pdf_path)
        stored = self._state.get(pdf_path.name)

        if stored is None:
            return "ingest"
        if stored["hash"] == current_hash:
            return "skip"
        return "reingest"

    def mark_ingested(self, pdf_path: Path) -> None:
        """Record that this PDF has been successfully ingested."""
        self._state[pdf_path.name] = {
            "hash": self.compute_hash(pdf_path),
            "ingested_at": datetime.utcnow().isoformat(),
            "size_bytes": pdf_path.stat().st_size,
        }
        self.save()

    def remove(self, filename: str) -> None:
        """Remove a file from CDC state (e.g. after deletion)."""
        self._state.pop(filename, None)
        self.save()

    def all_tracked(self) -> dict:
        return dict(self._state)


def classify_pdfs(
    pdf_dir: Path,
    cdc_state: CDCState,
) -> tuple[list[Path], list[Path], list[Path]]:
    """
    Scan pdf_dir and classify each PDF.

    Returns:
        to_ingest   — new files
        to_reingest — modified files
        to_skip     — unchanged files
    """
    to_ingest, to_reingest, to_skip = [], [], []

    for pdf in sorted(pdf_dir.glob("*.pdf")):
        action = cdc_state.classify(pdf)
        if action == "ingest":
            to_ingest.append(pdf)
        elif action == "reingest":
            to_reingest.append(pdf)
        else:
            to_skip.append(pdf)

    logger.info(
        f"CDC scan: {len(to_ingest)} new, "
        f"{len(to_reingest)} modified, "
        f"{len(to_skip)} unchanged"
    )
    return to_ingest, to_reingest, to_skip
