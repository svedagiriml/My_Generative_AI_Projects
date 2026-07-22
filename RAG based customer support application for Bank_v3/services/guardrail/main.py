"""
services/guardrail/main.py
Guardrail Service — FastAPI microservice (port 8003)

Purpose
-------
Detect and redact Personally Identifiable Information (PII) from LLM-generated
text BEFORE returning it to the customer.  Implemented with compiled regular
expressions — no external API, no cost, runs in-process.

PII Patterns Covered
--------------------
  - Aadhaar number         (12-digit Indian UID)
  - PAN card number        (Indian tax ID)
  - Indian mobile number   (10-digit, optional +91 prefix)
  - Indian phone numbers   (landline with STD code)
  - Email addresses
  - Credit/debit card numbers (13–19 digits, space/dash separated)
  - Bank account numbers   (9–18 digits, standalone)
  - IFSC code              (Indian bank branch code)
  - Date of birth          (various formats: DD/MM/YYYY, YYYY-MM-DD, etc.)
  - Passport number        (Indian format)
  - Driving licence        (Indian format)
  - IPv4 address
  - Names (heuristic: 2–4 capitalised words preceded by Mr/Mrs/Ms/Dr/Shri)

Each match is replaced with a typed placeholder, e.g.:
  <<AADHAAR_REDACTED>>, <<EMAIL_REDACTED>>, <<MOBILE_REDACTED>>

Endpoints
---------
  POST /guardrail/sanitise  — detect & redact PII
  POST /guardrail/detect    — detect only (no redaction, for audit)
  GET  /health
"""
import re
import sys
import time
from pathlib import Path
from contextlib import asynccontextmanager

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi import FastAPI
from shared.config.settings import get_settings
from shared.models.schemas import GuardrailRequest, GuardrailResponse, PIIMatch, HealthResponse
from shared.utils.logging_utils import setup_logger

logger = setup_logger("guardrail_service")
settings = get_settings()


# ── PII Pattern Registry ───────────────────────────────────────────────────────
#
# Each entry: (label, compiled_regex, replacement_token)
# Patterns ordered from most specific to least specific to avoid
# partial-match shadowing (e.g. card numbers before plain digit runs).

PII_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    # Credit / debit card (13–19 digits, optional spaces or dashes between groups)
    (
        "CREDIT_CARD",
        re.compile(
            r"\b(?:\d{4}[\s\-]?){3}\d{1,4}\b",
            re.IGNORECASE,
        ),
        "<<CARD_NUMBER_REDACTED>>",
    ),
    # Aadhaar: exactly 12 digits (may be space/dash separated as 4-4-4)
    (
        "AADHAAR",
        re.compile(
            r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b",
        ),
        "<<AADHAAR_REDACTED>>",
    ),
    # PAN card: AAAAA9999A (5 letters, 4 digits, 1 letter)
    (
        "PAN",
        re.compile(
            r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",
            re.IGNORECASE,
        ),
        "<<PAN_REDACTED>>",
    ),
    # Passport (Indian): 1 letter + 7 digits
    (
        "PASSPORT",
        re.compile(r"\b[A-Z][0-9]{7}\b", re.IGNORECASE),
        "<<PASSPORT_REDACTED>>",
    ),
    # IFSC code: 4 letters + 0 + 6 alphanumeric
    (
        "IFSC",
        re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.IGNORECASE),
        "<<IFSC_REDACTED>>",
    ),
    # Indian driving licence: state code + 2-digit year + 7 digits
    (
        "DRIVING_LICENCE",
        re.compile(
            r"\b[A-Z]{2}[\-\s]?\d{2}[\-\s]?\d{4}[\-\s]?\d{7}\b",
            re.IGNORECASE,
        ),
        "<<DL_REDACTED>>",
    ),
    # Bank account numbers: 9–18 digits (standalone, not part of larger number)
    (
        "BANK_ACCOUNT",
        re.compile(r"(?<!\d)\d{9,18}(?!\d)"),
        "<<ACCOUNT_NUMBER_REDACTED>>",
    ),
    # Email address
    (
        "EMAIL",
        re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b"),
        "<<EMAIL_REDACTED>>",
    ),
    # Indian mobile: optional +91 / 0, then 10 digits starting with 6–9
    (
        "MOBILE",
        re.compile(
            r"(?:\+91[\s\-]?|0)?[6-9]\d{9}\b",
        ),
        "<<MOBILE_REDACTED>>",
    ),
    # Landline with STD code: (0XX) XXXXXXXX or 0XX-XXXXXXXX
    (
        "PHONE",
        re.compile(
            r"\b0\d{2,4}[\s\-]\d{6,8}\b",
        ),
        "<<PHONE_REDACTED>>",
    ),
    # Date of birth in common formats
    (
        "DATE_OF_BIRTH",
        re.compile(
            r"\b(?:0?[1-9]|[12]\d|3[01])[\/\-\.](?:0?[1-9]|1[0-2])[\/\-\.](?:19|20)\d{2}\b"
            r"|"
            r"\b(?:19|20)\d{2}[\-\/](?:0?[1-9]|1[0-2])[\-\/](?:0?[1-9]|[12]\d|3[01])\b",
        ),
        "<<DOB_REDACTED>>",
    ),
    # IPv4 address
    (
        "IPV4",
        re.compile(
            r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
        ),
        "<<IP_ADDRESS_REDACTED>>",
    ),
    # Name heuristic: title + 2–4 capitalised words
    (
        "PERSON_NAME",
        re.compile(
            r"\b(?:Mr\.?|Mrs\.?|Ms\.?|Dr\.?|Shri|Smt\.?)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\b",
        ),
        "<<NAME_REDACTED>>",
    ),
]


# ── Core redaction logic ───────────────────────────────────────────────────────

def detect_pii(text: str) -> list[PIIMatch]:
    """Return all PII matches found in text (no redaction)."""
    found: list[PIIMatch] = []
    for label, pattern, replacement in PII_PATTERNS:
        for m in pattern.finditer(text):
            found.append(
                PIIMatch(
                    pii_type=label,
                    original=m.group(),
                    replacement=replacement,
                    start=m.start(),
                    end=m.end(),
                )
            )
    # Sort by position
    found.sort(key=lambda x: x.start)
    return found


def redact_pii(text: str) -> tuple[str, list[PIIMatch]]:
    """Replace PII in text with typed placeholders. Returns (sanitised, matches)."""
    matches = detect_pii(text)
    if not matches:
        return text, []

    # Build redacted string via non-overlapping replacement
    result = []
    cursor = 0
    used_spans: list[tuple[int, int]] = []

    for match in matches:
        # Skip if overlaps with a previously replaced span
        if any(s <= match.start < e or s < match.end <= e for s, e in used_spans):
            continue
        result.append(text[cursor : match.start])
        result.append(match.replacement)
        cursor = match.end
        used_spans.append((match.start, match.end))

    result.append(text[cursor:])
    sanitised = "".join(result)
    return sanitised, matches


# ── FastAPI app ────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Guardrail Service starting | {len(PII_PATTERNS)} PII patterns loaded")
    yield
    logger.info("Guardrail Service shutting down.")


app = FastAPI(
    title="BankRAG — Guardrail Service",
    version="2.0.0",
    lifespan=lifespan,
)


@app.post("/guardrail/sanitise", response_model=GuardrailResponse, tags=["Guardrail"])
async def sanitise(request: GuardrailRequest):
    """
    Detect and redact PII from LLM output text.
    Returns sanitised text + list of PII matches found.
    """
    t0 = time.perf_counter()
    sanitised, matches = redact_pii(request.text)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    if matches:
        logger.warning(
            f"PII redacted: {len(matches)} matches "
            f"({', '.join(set(m.pii_type for m in matches))}) "
            f"in {elapsed_ms:.2f}ms"
        )
    else:
        logger.debug(f"No PII found in {elapsed_ms:.2f}ms")

    return GuardrailResponse(
        original_text=request.text,
        sanitised_text=sanitised,
        pii_found=matches,
        pii_count=len(matches),
        session_id=request.session_id,
    )


@app.post("/guardrail/detect", tags=["Guardrail"])
async def detect_only(request: GuardrailRequest):
    """Detect PII without redacting (for audit / testing purposes)."""
    matches = detect_pii(request.text)
    return {
        "text": request.text,
        "pii_found": [m.model_dump() for m in matches],
        "pii_count": len(matches),
        "types_found": list(set(m.pii_type for m in matches)),
    }


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health():
    return HealthResponse(
        service="guardrail",
        status="ok",
        details={
            "pii_patterns_loaded": len(PII_PATTERNS),
            "pattern_types": [p[0] for p in PII_PATTERNS],
        },
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("services.guardrail.main:app", host="0.0.0.0", port=8003, reload=True)
