"""
pdf_loader.py — PDF ingestion, text extraction, and semantic chunking
"""
import logging
from pathlib import Path
from typing import List

from langchain.schema import Document
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyPDFLoader

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def load_pdf(pdf_path: str | Path) -> List[Document]:
    """Load a single PDF and return LangChain Documents (one per page)."""
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    logger.info(f"Loading PDF: {pdf_path.name}")
    loader = PyPDFLoader(str(pdf_path))
    pages = loader.load()

    # Enrich metadata
    for page in pages:
        page.metadata["source"] = pdf_path.name
        page.metadata["file_path"] = str(pdf_path)

    logger.info(f"  → {len(pages)} pages loaded from {pdf_path.name}")
    return pages


def load_pdfs_from_directory(directory: str | Path) -> List[Document]:
    """Load all PDFs in a directory."""
    directory = Path(directory)
    pdf_files = list(directory.glob("*.pdf"))

    if not pdf_files:
        logger.warning(f"No PDFs found in {directory}")
        return []

    all_docs: List[Document] = []
    for pdf_file in pdf_files:
        try:
            docs = load_pdf(pdf_file)
            all_docs.extend(docs)
        except Exception as e:
            logger.error(f"Failed to load {pdf_file.name}: {e}")

    logger.info(f"Total pages loaded: {len(all_docs)} from {len(pdf_files)} PDFs")
    return all_docs


def chunk_documents(documents: List[Document]) -> List[Document]:
    """
    Split documents into overlapping chunks for better retrieval.
    Uses RecursiveCharacterTextSplitter which respects sentence boundaries.
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", ". ", "! ", "? ", " ", ""],
        length_function=len,
    )

    chunks = splitter.split_documents(documents)

    # Filter out very short / noise chunks
    chunks = [c for c in chunks if len(c.page_content.strip()) > 50]

    logger.info(f"Created {len(chunks)} chunks from {len(documents)} pages")
    return chunks


def load_and_chunk_pdfs(source: str | Path) -> List[Document]:
    """
    Convenience function: load PDF(s) from a file or directory, then chunk.
    """
    source = Path(source)
    if source.is_file():
        docs = load_pdf(source)
    elif source.is_dir():
        docs = load_pdfs_from_directory(source)
    else:
        raise ValueError(f"Source must be a PDF file or directory: {source}")

    return chunk_documents(docs)
