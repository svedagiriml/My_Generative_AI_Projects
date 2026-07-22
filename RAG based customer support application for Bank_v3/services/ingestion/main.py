"""
services/ingestion/main.py
Ingestion Service — FastAPI microservice (port 8004)

Endpoints:
  POST /ingest/directory   — ingest all PDFs in data/pdfs/ (CDC-aware)
  POST /ingest/upload      — upload PDF file(s) directly
  GET  /ingest/status      — show CDC state (what's been ingested)
  GET  /health
"""
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi import FastAPI, UploadFile, File, HTTPException
from contextlib import asynccontextmanager

from services.ingestion.chunker import load_pdf_to_documents
from services.ingestion.cdc import CDCState, classify_pdfs
from shared.config.settings import get_settings
from shared.models.schemas import IngestResponse, HealthResponse
from shared.utils.logging_utils import setup_logger
from shared.utils.vector_store import add_documents, delete_by_source, collection_count

logger = setup_logger("ingestion_service")
settings = get_settings()
cdc = CDCState()

UPLOAD_DIR = settings.data_pdf_dir
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Ingestion Service starting …")
    yield
    logger.info("Ingestion Service shutting down.")


app = FastAPI(
    title="BankRAG — Ingestion Service",
    version="2.0.0",
    lifespan=lifespan,
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _ingest_pdf(pdf_path: Path) -> int:
    docs = load_pdf_to_documents(pdf_path)
    if not docs:
        return 0
    added = add_documents(docs)
    cdc.mark_ingested(pdf_path)
    return added


def _reingest_pdf(pdf_path: Path) -> int:
    logger.info(f"CDC: re-ingesting modified file {pdf_path.name}")
    deleted = delete_by_source(pdf_path.name)
    logger.info(f"  Deleted {deleted} stale chunks")
    return _ingest_pdf(pdf_path)


# ── Endpoints ──────────────────────────────────────────────────────────────────

@app.post("/ingest/directory", response_model=IngestResponse, tags=["Ingestion"])
async def ingest_directory():
    """
    CDC-aware ingestion of all PDFs in data/pdfs/.
    Only new or modified files are processed.
    """
    to_ingest, to_reingest, to_skip = classify_pdfs(UPLOAD_DIR, cdc)
    processed, skipped, total_chunks = [], [], 0

    for pdf in to_ingest:
        try:
            total_chunks += _ingest_pdf(pdf)
            processed.append(pdf.name)
        except Exception as e:
            logger.error(f"Failed to ingest {pdf.name}: {e}")

    for pdf in to_reingest:
        try:
            total_chunks += _reingest_pdf(pdf)
            processed.append(f"{pdf.name} (updated)")
        except Exception as e:
            logger.error(f"Failed to re-ingest {pdf.name}: {e}")

    skipped = [p.name for p in to_skip]

    return IngestResponse(
        message=f"Processed {len(processed)} file(s), skipped {len(skipped)} unchanged.",
        files_processed=processed,
        files_skipped=skipped,
        chunks_added=total_chunks,
    )


@app.post("/ingest/upload", response_model=IngestResponse, tags=["Ingestion"])
async def ingest_upload(files: list[UploadFile] = File(...)):
    """Upload and immediately ingest PDF files."""
    saved: list[Path] = []
    for upload in files:
        if not upload.filename.lower().endswith(".pdf"):
            raise HTTPException(400, f"Only PDF files accepted. Got: {upload.filename}")
        dest = UPLOAD_DIR / upload.filename
        with dest.open("wb") as f:
            shutil.copyfileobj(upload.file, f)
        saved.append(dest)

    processed, total_chunks = [], 0
    for pdf in saved:
        action = cdc.classify(pdf)
        try:
            if action == "reingest":
                total_chunks += _reingest_pdf(pdf)
            else:
                total_chunks += _ingest_pdf(pdf)
            processed.append(pdf.name)
        except Exception as e:
            logger.error(f"Upload ingest failed for {pdf.name}: {e}")

    return IngestResponse(
        message=f"Uploaded and ingested {len(processed)} file(s).",
        files_processed=processed,
        files_skipped=[],
        chunks_added=total_chunks,
    )


@app.get("/ingest/status", tags=["Ingestion"])
async def ingest_status():
    """Return CDC state — what files have been ingested and when."""
    return {
        "tracked_files": cdc.all_tracked(),
        "total_chunks_in_store": collection_count(),
        "pdf_directory": str(UPLOAD_DIR),
    }


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    return HealthResponse(
        service="ingestion",
        status="ok",
        details={
            "chunks_in_store": collection_count(),
            "tracked_pdfs": len(cdc.all_tracked()),
            "embedding_model": settings.embedding_model,
        },
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("services.ingestion.main:app", host="0.0.0.0", port=8004, reload=True)
