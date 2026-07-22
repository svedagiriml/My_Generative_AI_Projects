"""services/guardrail/pii.py — PII redaction (13 patterns, same as v3)"""
import re
from dataclasses import dataclass

@dataclass
class PIIMatch:
    pii_type: str
    original: str
    replacement: str
    start: int
    end: int

PII_PATTERNS = [
    ("CREDIT_CARD",    re.compile(r"\b(?:\d{4}[\s\-]?){3}\d{1,4}\b"), "<<CARD_REDACTED>>"),
    ("AADHAAR",        re.compile(r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b"), "<<AADHAAR_REDACTED>>"),
    ("PAN",            re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.I), "<<PAN_REDACTED>>"),
    ("PASSPORT",       re.compile(r"\b[A-Z][0-9]{7}\b", re.I), "<<PASSPORT_REDACTED>>"),
    ("IFSC",           re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.I), "<<IFSC_REDACTED>>"),
    ("DRIVING_LICENCE",re.compile(r"\b[A-Z]{2}[\-\s]?\d{2}[\-\s]?\d{4}[\-\s]?\d{7}\b", re.I), "<<DL_REDACTED>>"),
    ("BANK_ACCOUNT",   re.compile(r"(?<!\d)\d{9,18}(?!\d)"), "<<ACCOUNT_REDACTED>>"),
    ("EMAIL",          re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b"), "<<EMAIL_REDACTED>>"),
    ("MOBILE",         re.compile(r"(?:\+91[\s\-]?|0)?[6-9]\d{9}\b"), "<<MOBILE_REDACTED>>"),
    ("PHONE",          re.compile(r"\b0\d{2,4}[\s\-]\d{6,8}\b"), "<<PHONE_REDACTED>>"),
    ("DATE_OF_BIRTH",  re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])[\/\-\.](?:0?[1-9]|1[0-2])[\/\-\.](?:19|20)\d{2}\b"), "<<DOB_REDACTED>>"),
    ("IPV4",           re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<<IP_REDACTED>>"),
    ("PERSON_NAME",    re.compile(r"\b(?:Mr\.?|Mrs\.?|Ms\.?|Dr\.?|Shri|Smt\.?)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\b"), "<<NAME_REDACTED>>"),
]

def detect_pii(text: str) -> list[PIIMatch]:
    found = []
    for label, pattern, replacement in PII_PATTERNS:
        for m in pattern.finditer(text):
            found.append(PIIMatch(label, m.group(), replacement, m.start(), m.end()))
    found.sort(key=lambda x: x.start)
    return found

def redact_pii(text: str) -> tuple[str, list[PIIMatch]]:
    matches = detect_pii(text)
    if not matches:
        return text, []
    result, cursor, used = [], 0, []
    for m in matches:
        if any(s <= m.start < e or s < m.end <= e for s, e in used):
            continue
        result.append(text[cursor:m.start])
        result.append(m.replacement)
        cursor = m.end
        used.append((m.start, m.end))
    result.append(text[cursor:])
    return "".join(result), matches
