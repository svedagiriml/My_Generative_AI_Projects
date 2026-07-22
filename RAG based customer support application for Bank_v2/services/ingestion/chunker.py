"""
services/ingestion/chunker.py

Structure-Aware Chunking Pipeline
==================================
Strategy:
  1. Convert PDF → Markdown using pdfplumber (preserves headings, paragraphs, tables)
  2. Parse Markdown into structural blocks:
       - Heading blocks    (# / ## / ###)
       - Paragraph blocks  (plain text)
       - Table blocks      (Markdown pipe tables  |col|col|)
  3. Each block becomes ONE chunk, preserving semantic meaning.
  4. Long paragraphs that exceed max_chunk_chars are split at sentence
     boundaries (not mid-sentence), with overlap.

Table Handling
--------------
Tables in PDFs are extracted by pdfplumber as structured row/cell data and
converted to Markdown pipe syntax, e.g.:

  | Feature       | Home Loan    | Personal Loan |
  |---------------|-------------|---------------|
  | Max Tenure    | 30 years    | 5 years       |
  | Interest Rate | 8.5%–9.5%  | 10%–18%       |

Each table becomes a SINGLE chunk (chunk_type="table") so the LLM sees the
complete comparative context — not fragmented rows. The section heading that
immediately precedes the table is stored in metadata so retrieval can surface
the right table even when the query mentions only the heading.

If a table is extremely large (>max_chunk_chars), it is kept intact and NOT
split — better to send a large table than lose relational data between rows.
"""
import hashlib
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Generator

import pdfplumber
from langchain.schema import Document

from shared.config.settings import get_settings
from shared.utils.logging_utils import setup_logger

logger = setup_logger("chunker")
settings = get_settings()


# ── Data classes ──────────────────────────────────────────────────────────────

@dataclass
class StructuredBlock:
    """One logical unit parsed from the Markdown representation of a PDF page."""
    block_type: str           # "heading" | "paragraph" | "table"
    content: str
    level: int = 0            # heading level 1–3; 0 for non-headings
    section_heading: str = "" # nearest parent heading (context for retrieval)
    page_num: int = 0
    source_file: str = ""


# ── PDF → Markdown ─────────────────────────────────────────────────────────────

def pdf_page_to_markdown(page) -> str:
    """
    Convert a single pdfplumber page to a Markdown string.

    Text blocks → paragraphs separated by blank lines.
    Tables       → Markdown pipe tables.
    """
    md_parts: list[str] = []

    # Extract tables first (with their bounding boxes) so we can skip
    # the overlapping text regions later.
    tables = page.extract_tables()
    table_bboxes = [t.bbox for t in page.find_tables()] if hasattr(page, "find_tables") else []

    # -- Tables --
    for table in tables:
        if not table or not table[0]:
            continue
        md_table = _table_to_markdown(table)
        if md_table:
            md_parts.append(md_table)

    # -- Text (excluding table regions) --
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if words:
        text = page.extract_text(x_tolerance=3, y_tolerance=3) or ""
        if text.strip():
            md_parts.append(text.strip())

    return "\n\n".join(md_parts)


def _table_to_markdown(table: list[list]) -> str:
    """Convert a pdfplumber table (list of rows, each a list of cells) to Markdown."""
    if not table:
        return ""

    # Sanitise cells
    def clean(cell) -> str:
        if cell is None:
            return ""
        return str(cell).replace("\n", " ").replace("|", "\\|").strip()

    rows = [[clean(cell) for cell in row] for row in table]

    # Use first row as header
    header = rows[0]
    separator = ["-" * max(len(h), 3) for h in header]
    data_rows = rows[1:]

    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(separator) + " |",
    ]
    for row in data_rows:
        # Pad row to header width
        padded = row + [""] * (len(header) - len(row))
        lines.append("| " + " | ".join(padded[:len(header)]) + " |")

    return "\n".join(lines)


# ── Markdown → Structural Blocks ───────────────────────────────────────────────

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)$")
_TABLE_ROW_RE = re.compile(r"^\|.+\|$")


def markdown_to_blocks(
    markdown: str,
    page_num: int = 0,
    source_file: str = "",
) -> list[StructuredBlock]:
    """
    Parse a Markdown string into StructuredBlocks.

    Algorithm:
      - Iterate lines.
      - Consecutive table rows → one table block.
      - Heading line → heading block (also updates current_heading context).
      - Everything else → accumulated into a paragraph block (flushed on
        blank line or structural boundary).
    """
    blocks: list[StructuredBlock] = []
    current_heading = ""
    para_lines: list[str] = []
    table_lines: list[str] = []
    in_table = False

    def flush_para():
        nonlocal para_lines
        text = "\n".join(para_lines).strip()
        if len(text) >= settings.min_chunk_chars:
            blocks.append(StructuredBlock(
                block_type="paragraph",
                content=text,
                section_heading=current_heading,
                page_num=page_num,
                source_file=source_file,
            ))
        para_lines = []

    def flush_table():
        nonlocal table_lines
        text = "\n".join(table_lines).strip()
        if text:
            blocks.append(StructuredBlock(
                block_type="table",
                content=text,
                section_heading=current_heading,
                page_num=page_num,
                source_file=source_file,
            ))
        table_lines = []

    for line in markdown.splitlines():
        # ── Table line ──
        if _TABLE_ROW_RE.match(line.strip()):
            if para_lines:
                flush_para()
            in_table = True
            table_lines.append(line)
            continue

        # ── End of table ──
        if in_table and not _TABLE_ROW_RE.match(line.strip()):
            flush_table()
            in_table = False

        # ── Heading ──
        m = _HEADING_RE.match(line.strip())
        if m:
            flush_para()
            level = len(m.group(1))
            heading_text = m.group(2).strip()
            current_heading = heading_text
            blocks.append(StructuredBlock(
                block_type="heading",
                content=heading_text,
                level=level,
                section_heading=current_heading,
                page_num=page_num,
                source_file=source_file,
            ))
            continue

        # ── Blank line → flush paragraph ──
        if not line.strip():
            flush_para()
            continue

        para_lines.append(line)

    # Flush remaining
    if in_table:
        flush_table()
    flush_para()

    return blocks


# ── Long-paragraph splitter ────────────────────────────────────────────────────

def split_long_paragraph(block: StructuredBlock) -> list[StructuredBlock]:
    """
    If a paragraph block exceeds max_chunk_chars, split at sentence boundaries
    with overlap. Tables are NEVER split.
    """
    if block.block_type == "table":
        return [block]           # keep table intact regardless of size

    if len(block.content) <= settings.max_chunk_chars:
        return [block]

    # Split at sentence boundaries: ". ", "! ", "? ", "\n"
    sentence_endings = re.compile(r"(?<=[.!?])\s+")
    sentences = sentence_endings.split(block.content)

    sub_chunks: list[StructuredBlock] = []
    buffer = ""
    overlap_text = ""

    for sentence in sentences:
        if len(buffer) + len(sentence) + 1 > settings.max_chunk_chars and buffer:
            sub_chunks.append(StructuredBlock(
                block_type=block.block_type,
                content=(overlap_text + " " + buffer).strip(),
                section_heading=block.section_heading,
                page_num=block.page_num,
                source_file=block.source_file,
            ))
            # Compute overlap: last N chars of buffer
            overlap_text = buffer[-settings.chunk_overlap_chars:].strip()
            buffer = sentence
        else:
            buffer = (buffer + " " + sentence).strip() if buffer else sentence

    if buffer:
        sub_chunks.append(StructuredBlock(
            block_type=block.block_type,
            content=(overlap_text + " " + buffer).strip(),
            section_heading=block.section_heading,
            page_num=block.page_num,
            source_file=block.source_file,
        ))

    return sub_chunks


# ── Block → LangChain Document ────────────────────────────────────────────────

def block_to_document(block: StructuredBlock) -> Document:
    """Convert a StructuredBlock to a LangChain Document with rich metadata."""
    chunk_id = _make_chunk_id(block)
    return Document(
        page_content=block.content,
        metadata={
            "chunk_id": chunk_id,
            "chunk_type": block.block_type,
            "section_heading": block.section_heading,
            "source": block.source_file,
            "page": block.page_num,
        },
    )


def _make_chunk_id(block: StructuredBlock) -> str:
    raw = f"{block.source_file}|{block.page_num}|{block.content[:120]}"
    return hashlib.md5(raw.encode()).hexdigest()[:16]


# ── Main entry point ──────────────────────────────────────────────────────────

def load_pdf_to_documents(pdf_path: str | Path) -> list[Document]:
    """
    Full pipeline: PDF → Markdown → StructuredBlocks → LangChain Documents.

    Returns one Document per logical semantic unit (heading / paragraph / table).
    """
    pdf_path = Path(pdf_path)
    logger.info(f"Processing: {pdf_path.name}")

    documents: list[Document] = []

    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            try:
                markdown = pdf_page_to_markdown(page)
                if not markdown.strip():
                    continue
                blocks = markdown_to_blocks(
                    markdown,
                    page_num=page_num,
                    source_file=pdf_path.name,
                )
                for block in blocks:
                    for sub_block in split_long_paragraph(block):
                        if len(sub_block.content.strip()) >= settings.min_chunk_chars:
                            documents.append(block_to_document(sub_block))
            except Exception as e:
                logger.warning(f"  Page {page_num} failed: {e}")

    logger.info(f"  → {len(documents)} chunks from {pdf_path.name}")
    return documents
