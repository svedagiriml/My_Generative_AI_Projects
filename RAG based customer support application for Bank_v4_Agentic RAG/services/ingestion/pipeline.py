"""
services/ingestion/pipeline.py
Dual-sink ingestion: PDF chunks → ChromaDB (vector) + Neo4j (graph)
"""
from __future__ import annotations
import asyncio
from pathlib import Path
from shared.config.settings import get_settings
from shared.models.schemas import IngestResponse
from shared.utils.vector_store import add_documents, delete_by_source
from shared.utils.logging_utils import setup_logger
from graph.neo4j.entity_extractor import extract_and_merge
from services.ingestion.cdc import CDCState, classify_pdfs
from services.ingestion.chunker import load_pdf_to_documents

logger = setup_logger("ingestion_pipeline")
settings = get_settings()


async def _ingest_pdf(pdf_path: Path, cdc: CDCState) -> tuple[int, int, int]:
    """Returns (chunks_added, entities_added, rels_added)."""
    docs = await asyncio.to_thread(load_pdf_to_documents, pdf_path)
    if not docs:
        return 0, 0, 0

    # Vector sink
    chunks_added = await asyncio.to_thread(add_documents, docs)

    # Graph sink — extract entities from each chunk
    total_entities, total_rels = 0, 0
    for doc in docs:
        e, r = await asyncio.to_thread(
            extract_and_merge,
            doc.page_content,
            doc.metadata.get("chunk_id", "")
        )
        total_entities += e
        total_rels += r

    cdc.mark_ingested(pdf_path)
    logger.info(f"  {pdf_path.name}: {chunks_added} chunks, "
                f"{total_entities} entities, {total_rels} rels")
    return chunks_added, total_entities, total_rels


async def run_ingestion(pdf_dir: Path) -> IngestResponse:
    pdf_dir = Path(pdf_dir)
    pdf_dir.mkdir(parents=True, exist_ok=True)
    cdc = CDCState()

    to_ingest, to_reingest, to_skip = classify_pdfs(pdf_dir, cdc)

    processed, skipped = [], []
    total_chunks, total_entities, total_rels = 0, 0, 0

    for pdf in to_reingest:
        await asyncio.to_thread(delete_by_source, pdf.name)
        c, e, r = await _ingest_pdf(pdf, cdc)
        total_chunks += c; total_entities += e; total_rels += r
        processed.append(f"{pdf.name} (updated)")

    for pdf in to_ingest:
        c, e, r = await _ingest_pdf(pdf, cdc)
        total_chunks += c; total_entities += e; total_rels += r
        processed.append(pdf.name)

    skipped = [p.name for p in to_skip]

    return IngestResponse(
        message=f"Ingested {len(processed)} PDFs into ChromaDB + Neo4j.",
        files_processed=processed,
        files_skipped=skipped,
        vector_chunks_added=total_chunks,
        graph_entities_added=total_entities,
        graph_relationships_added=total_rels,
    )
