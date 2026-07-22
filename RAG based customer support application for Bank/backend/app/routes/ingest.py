"""
routes/ingest.py — /api/ingest endpoint for uploading PDF knowledge base files
"""
import logging
import shutil
from pathlib import Path

from fastapi import APIRouter, UploadFile, File, HTTPException

from app.models.schemas import IngestResponse
from app.services.pdf_loader import load_and_chunk_pdfs
from app.services.vector_store import add_documents

router = APIRouter(prefix="/api", tags=["Ingestion"])
logger = logging.getLogger(__name__)

UPLOAD_DIR = Path("./data/pdfs")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@router.post("/ingest", response_model=IngestResponse)
async def ingest_pdfs(files: list[UploadFile] = File(...)):
    """
    Upload one or more PDF files to build / extend the knowledge base.

    Steps:
    1. Save PDFs to disk
    2. Parse & chunk text
    3. Embed & upsert into ChromaDB
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files provided.")

    saved_paths = []
    for upload in files:
        if not upload.filename.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=400,
                detail=f"Only PDF files accepted. Got: {upload.filename}",
            )
        dest = UPLOAD_DIR / upload.filename
        with dest.open("wb") as f:
            shutil.copyfileobj(upload.file, f)
        saved_paths.append(dest)
        logger.info(f"Saved upload: {dest}")

    try:
        chunks = load_and_chunk_pdfs(UPLOAD_DIR)
        count = add_documents(chunks)
    except Exception as e:
        logger.exception("Error during PDF ingestion")
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {str(e)}")

    return IngestResponse(
        message=f"Successfully ingested {len(saved_paths)} file(s).",
        files_processed=[p.name for p in saved_paths],
        chunks_added=count,
    )


@router.post("/ingest/directory", response_model=IngestResponse)
async def ingest_from_directory():
    """
    Ingest all PDFs already present in the data/pdfs directory.
    Useful when PDFs are pre-loaded (e.g. via Docker volume or scripts/ingest_pdfs.py).
    """
    try:
        chunks = load_and_chunk_pdfs(UPLOAD_DIR)
        count = add_documents(chunks)
        files = [f.name for f in UPLOAD_DIR.glob("*.pdf")]
    except Exception as e:
        logger.exception("Directory ingestion error")
        raise HTTPException(status_code=500, detail=str(e))

    return IngestResponse(
        message=f"Ingested {len(files)} PDF(s) from data/pdfs directory.",
        files_processed=files,
        chunks_added=count,
    )
