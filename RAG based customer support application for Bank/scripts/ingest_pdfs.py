#!/usr/bin/env python3
"""
scripts/ingest_pdfs.py

CLI tool to bulk-ingest PDFs into the ChromaDB vector store.
Run this BEFORE starting the API server if your PDFs are pre-loaded.

Usage:
    python scripts/ingest_pdfs.py                      # ingest data/pdfs/
    python scripts/ingest_pdfs.py --dir /path/to/pdfs  # custom directory
    python scripts/ingest_pdfs.py --file loan_guide.pdf # single file
"""
import argparse
import logging
import sys
from pathlib import Path

# Ensure the backend package is on the Python path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.services.pdf_loader import load_and_chunk_pdfs
from app.services.vector_store import add_documents, collection_count

logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Ingest PDFs into BankRAG knowledge base")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dir", type=str, default="./backend/data/pdfs",
                       help="Directory containing PDF files (default: ./backend/data/pdfs)")
    group.add_argument("--file", type=str, help="Path to a single PDF file")
    args = parser.parse_args()

    source = args.file if args.file else args.dir
    logger.info(f"Source: {source}")
    logger.info(f"Chunks in store before ingestion: {collection_count()}")

    chunks = load_and_chunk_pdfs(source)
    if not chunks:
        logger.warning("No chunks generated. Check that PDFs exist and are readable.")
        sys.exit(1)

    added = add_documents(chunks)
    logger.info(f"Chunks added: {added}")
    logger.info(f"Total chunks in store: {collection_count()}")
    logger.info("✓ Ingestion complete. You can now start the API server.")


if __name__ == "__main__":
    main()
