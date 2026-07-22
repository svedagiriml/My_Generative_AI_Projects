"""
tests/unit/test_guardrail.py
Run: pytest tests/unit/test_guardrail.py -v
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from services.guardrail.main import detect_pii, redact_pii


class TestPIIDetection:

    def test_email_detected(self):
        text = "Please send the documents to rajesh.kumar@example.com for processing."
        matches = detect_pii(text)
        types = [m.pii_type for m in matches]
        assert "EMAIL" in types

    def test_mobile_detected(self):
        text = "You can reach our agent at 9876543210 for assistance."
        matches = detect_pii(text)
        types = [m.pii_type for m in matches]
        assert "MOBILE" in types

    def test_mobile_with_prefix(self):
        text = "Call +91-9876543210 for home loan queries."
        matches = detect_pii(text)
        assert any(m.pii_type == "MOBILE" for m in matches)

    def test_pan_detected(self):
        text = "Your PAN ABCDE1234F has been verified successfully."
        matches = detect_pii(text)
        assert any(m.pii_type == "PAN" for m in matches)

    def test_aadhaar_detected(self):
        text = "Aadhaar number 1234 5678 9012 linked to your account."
        matches = detect_pii(text)
        assert any(m.pii_type == "AADHAAR" for m in matches)

    def test_ifsc_detected(self):
        text = "Transfer to HDFC0001234 for the loan disbursement."
        matches = detect_pii(text)
        assert any(m.pii_type == "IFSC" for m in matches)

    def test_name_detected(self):
        text = "Dear Mr. Rajesh Kumar, your loan application has been approved."
        matches = detect_pii(text)
        assert any(m.pii_type == "PERSON_NAME" for m in matches)

    def test_dob_detected(self):
        text = "Date of birth: 15/08/1985 as per KYC records."
        matches = detect_pii(text)
        assert any(m.pii_type == "DATE_OF_BIRTH" for m in matches)

    def test_no_pii(self):
        text = "The maximum tenure for a home loan is 30 years."
        matches = detect_pii(text)
        assert len(matches) == 0

    def test_redaction_replaces_text(self):
        text = "Contact rajesh@bank.com or call 9876543210."
        sanitised, matches = redact_pii(text)
        assert "rajesh@bank.com" not in sanitised
        assert "9876543210" not in sanitised
        assert "<<EMAIL_REDACTED>>" in sanitised
        assert "<<MOBILE_REDACTED>>" in sanitised

    def test_redaction_preserves_non_pii(self):
        text = "Your home loan of ₹50 lakh has been approved. EMI: ₹45,000."
        sanitised, matches = redact_pii(text)
        assert sanitised == text
        assert len(matches) == 0

    def test_multiple_pii_types(self):
        text = (
            "Dear Mr. Suresh Patel, your PAN ABCDE1234F and Aadhaar 1234-5678-9012 "
            "have been verified. Contact us at suresh@mail.com."
        )
        sanitised, matches = redact_pii(text)
        assert len(matches) >= 3
        assert "ABCDE1234F" not in sanitised
        assert "suresh@mail.com" not in sanitised


class TestChunker:
    """Basic sanity checks for the structure-aware chunker."""

    def test_table_to_markdown(self):
        from services.ingestion.chunker import _table_to_markdown
        table = [
            ["Feature", "Home Loan", "Personal Loan"],
            ["Max Tenure", "30 years", "5 years"],
            ["Rate", "8.5%", "12%"],
        ]
        md = _table_to_markdown(table)
        assert "|" in md
        assert "Home Loan" in md
        assert "30 years" in md

    def test_block_split_long_paragraph(self):
        from services.ingestion.chunker import split_long_paragraph, StructuredBlock
        long_text = ("This is a sentence about home loans. " * 60).strip()
        block = StructuredBlock(
            block_type="paragraph",
            content=long_text,
            source_file="test.pdf",
        )
        sub_blocks = split_long_paragraph(block)
        assert len(sub_blocks) > 1
        for sb in sub_blocks:
            assert len(sb.content) <= 1500 + 200  # max + slight overflow tolerance

    def test_table_never_split(self):
        from services.ingestion.chunker import split_long_paragraph, StructuredBlock
        table_text = ("| col1 | col2 |\n| --- | --- |\n" + "| data | data |\n" * 100)
        block = StructuredBlock(
            block_type="table",
            content=table_text,
            source_file="test.pdf",
        )
        sub_blocks = split_long_paragraph(block)
        assert len(sub_blocks) == 1  # tables are NEVER split
