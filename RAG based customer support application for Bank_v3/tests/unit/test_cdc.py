"""
tests/unit/test_cdc.py
"""
import sys
import json
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def test_new_file_classified_as_ingest(tmp_path):
    from services.ingestion.cdc import CDCState
    state = CDCState(tmp_path / "cdc.json")
    pdf = tmp_path / "test.pdf"
    pdf.write_bytes(b"%PDF-1.4 test content")
    assert state.classify(pdf) == "ingest"


def test_unchanged_file_classified_as_skip(tmp_path):
    from services.ingestion.cdc import CDCState
    state = CDCState(tmp_path / "cdc.json")
    pdf = tmp_path / "loan.pdf"
    pdf.write_bytes(b"%PDF-1.4 home loan guide")
    state.mark_ingested(pdf)
    assert state.classify(pdf) == "skip"


def test_modified_file_classified_as_reingest(tmp_path):
    from services.ingestion.cdc import CDCState
    state = CDCState(tmp_path / "cdc.json")
    pdf = tmp_path / "loan.pdf"
    pdf.write_bytes(b"%PDF-1.4 original content")
    state.mark_ingested(pdf)
    pdf.write_bytes(b"%PDF-1.4 updated content with new interest rates")
    assert state.classify(pdf) == "reingest"


def test_state_persists_across_instances(tmp_path):
    from services.ingestion.cdc import CDCState
    state_file = tmp_path / "cdc.json"
    pdf = tmp_path / "loan.pdf"
    pdf.write_bytes(b"%PDF content")

    s1 = CDCState(state_file)
    s1.mark_ingested(pdf)

    s2 = CDCState(state_file)
    assert s2.classify(pdf) == "skip"


def test_classify_pdfs_categorises_correctly(tmp_path):
    from services.ingestion.cdc import CDCState, classify_pdfs
    state = CDCState(tmp_path / "cdc.json")

    new_pdf = tmp_path / "new.pdf"
    new_pdf.write_bytes(b"%PDF new")

    existing_pdf = tmp_path / "existing.pdf"
    existing_pdf.write_bytes(b"%PDF existing")
    state.mark_ingested(existing_pdf)

    to_ingest, to_reingest, to_skip = classify_pdfs(tmp_path, state)
    assert new_pdf in to_ingest
    assert existing_pdf in to_skip
    assert len(to_reingest) == 0
