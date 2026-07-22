"""
graph/neo4j/entity_extractor.py

Extracts named entities and relationships from loan-domain text chunks,
then merges them into the Neo4j knowledge graph.

Entity types extracted:
  LoanProduct   — home loan, personal loan, car loan ...
  Requirement   — CIBIL score 700, 21-65 years of age ...
  Feature       — interest rate 8.5%, tenure 30 years, processing fee 1% ...
  Document      — salary slip, Form 16, ITR, Aadhaar ...
  RegulatoryBody — RBI, NHB ...

Approach: rule-based regex NER (no model download needed).
For production, swap `_extract_entities_regex` for an NER model like
spaCy or GLiNER. The rest of the pipeline stays unchanged.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path
from shared.utils.logging_utils import setup_logger
from graph.neo4j.client import run_query

logger = setup_logger("entity_extractor")

LOAN_PRODUCTS = [
    "home loan", "personal loan", "car loan", "auto loan",
    "education loan", "student loan", "loan against property",
    "lap", "vehicle loan", "mortgage",
]

REGULATORY_BODIES = ["rbi", "reserve bank of india", "nhb", "national housing bank",
                     "sebi", "irda", "nabard"]

DOC_PATTERNS = [
    r"salary slip[s]?", r"form\s*16", r"itr", r"income tax return",
    r"aadhaar", r"pan card", r"passport", r"driving licen[cs]e",
    r"bank statement[s]?", r"property document[s]?", r"proforma invoice",
    r"audited balance sheet[s]?",
]

FEATURE_PATTERNS = [
    (r"(\d+(?:\.\d+)?)\s*%\s*(?:to|–|-)\s*(\d+(?:\.\d+)?)\s*%\s*(?:p\.?a\.?|per annum|interest)",
     "interest_rate_range"),
    (r"(\d+(?:\.\d+)?)\s*%\s*(?:p\.?a\.?|per annum|interest rate)",
     "interest_rate"),
    (r"(?:up to|maximum|max)?\s*(?:rs\.?|₹)\s*([\d,]+(?:\s*(?:lakh|crore|l|cr))?)",
     "loan_amount"),
    (r"(\d+)\s*years?\s*(?:tenure|term|period)",
     "tenure_years"),
    (r"(\d+(?:\.\d+)?)\s*%\s*(?:processing fee|origination fee)",
     "processing_fee"),
    (r"cibil\s*score\s*(?:of\s*)?(\d{3})",
     "cibil_score"),
    (r"(\d+)\s*(?:to|-)\s*(\d+)\s*years?\s*(?:of age|age)",
     "age_criteria"),
    (r"(?:ltv|loan.to.value)\s*(?:ratio)?\s*(?:of\s*)?(\d+)\s*%",
     "ltv_ratio"),
]


@dataclass
class ExtractedEntity:
    name: str
    entity_type: str
    properties: dict = field(default_factory=dict)
    source_chunk_id: str = ""
    source_text: str = ""


@dataclass
class ExtractedRelationship:
    from_entity: str
    from_type: str
    to_entity: str
    to_type: str
    rel_type: str
    properties: dict = field(default_factory=dict)


def _extract_entities_regex(text: str, chunk_id: str) -> list[ExtractedEntity]:
    entities = []
    text_lower = text.lower()

    # Loan products
    for lp in LOAN_PRODUCTS:
        if lp in text_lower:
            canonical = lp.title()
            if lp in ["lap", "loan against property"]:
                canonical = "Loan Against Property"
            entities.append(ExtractedEntity(
                name=canonical, entity_type="LoanProduct",
                source_chunk_id=chunk_id, source_text=text[:200]
            ))

    # Regulatory bodies
    for rb in REGULATORY_BODIES:
        if rb in text_lower:
            entities.append(ExtractedEntity(
                name=rb.upper() if len(rb) <= 5 else rb.title(),
                entity_type="RegulatoryBody",
                source_chunk_id=chunk_id, source_text=text[:200]
            ))

    # Documents required
    for pat in DOC_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            entities.append(ExtractedEntity(
                name=m.group(0).title().strip(), entity_type="Document",
                properties={"doc_type": "kyc_or_financial"},
                source_chunk_id=chunk_id, source_text=text[:200]
            ))

    # Features (rates, amounts, tenure)
    for pat, feat_type in FEATURE_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            val = m.group(0).strip()
            entities.append(ExtractedEntity(
                name=f"{feat_type}:{val[:60]}",
                entity_type="Feature",
                properties={"feature_type": feat_type, "value": val},
                source_chunk_id=chunk_id, source_text=text[:200]
            ))

    return entities


def _infer_relationships(
    entities: list[ExtractedEntity],
) -> list[ExtractedRelationship]:
    rels = []
    loan_products = [e for e in entities if e.entity_type == "LoanProduct"]
    features      = [e for e in entities if e.entity_type == "Feature"]
    docs          = [e for e in entities if e.entity_type == "Document"]
    regs          = [e for e in entities if e.entity_type == "RegulatoryBody"]

    for lp in loan_products:
        for feat in features:
            rels.append(ExtractedRelationship(
                from_entity=lp.name, from_type="LoanProduct",
                to_entity=feat.name, to_type="Feature",
                rel_type="HAS_FEATURE",
                properties={"feature_type": feat.properties.get("feature_type", "")},
            ))
        for doc in docs:
            rels.append(ExtractedRelationship(
                from_entity=lp.name, from_type="LoanProduct",
                to_entity=doc.name, to_type="Document",
                rel_type="REQUIRES",
                properties={"requirement_type": "documentation"},
            ))
        for reg in regs:
            rels.append(ExtractedRelationship(
                from_entity=lp.name, from_type="LoanProduct",
                to_entity=reg.name, to_type="RegulatoryBody",
                rel_type="GOVERNED_BY",
            ))
    return rels


def _merge_entity(entity: ExtractedEntity) -> None:
    """MERGE entity into Neo4j (idempotent)."""
    label = entity.entity_type
    props = {"name": entity.name, **entity.properties}

    if label == "LoanProduct":
        run_query(
            "MERGE (n:LoanProduct {name:$name}) SET n += $props",
            {"name": entity.name, "props": props}
        )
    elif label == "Feature":
        run_query(
            "MERGE (n:Feature {name:$name}) SET n += $props",
            {"name": entity.name, "props": props}
        )
    elif label == "Document":
        run_query(
            "MERGE (n:Document {name:$name}) SET n += $props",
            {"name": entity.name, "props": props}
        )
    elif label == "RegulatoryBody":
        run_query(
            "MERGE (n:RegulatoryBody {name:$name})",
            {"name": entity.name}
        )

    # Link to source chunk
    if entity.source_chunk_id:
        run_query(
            """
            MATCH (n {name:$name})
            MERGE (c:Chunk {chunk_id:$cid})
            ON CREATE SET c.content_preview = $preview
            MERGE (n)-[:DOCUMENTED_IN]->(c)
            """,
            {"name": entity.name, "cid": entity.source_chunk_id,
             "preview": entity.source_text[:200]}
        )


def _merge_relationship(rel: ExtractedRelationship) -> None:
    cypher = f"""
        MERGE (a:{rel.from_type} {{name:$from_name}})
        MERGE (b:{rel.to_type}   {{name:$to_name}})
        MERGE (a)-[r:{rel.rel_type}]->(b)
        SET r += $props
    """
    run_query(cypher, {
        "from_name": rel.from_entity,
        "to_name": rel.to_entity,
        "props": rel.properties,
    })


def extract_and_merge(text: str, chunk_id: str) -> tuple[int, int]:
    """
    Extract entities + relationships from text and merge into Neo4j.
    Returns (entities_added, relationships_added).
    """
    entities = _extract_entities_regex(text, chunk_id)
    # Deduplicate by (name, type)
    seen = set()
    unique_entities = []
    for e in entities:
        key = (e.name, e.entity_type)
        if key not in seen:
            seen.add(key)
            unique_entities.append(e)

    relationships = _infer_relationships(unique_entities)

    for e in unique_entities:
        try:
            _merge_entity(e)
        except Exception as ex:
            logger.warning(f"Entity merge failed: {e.name} — {ex}")

    for r in relationships:
        try:
            _merge_relationship(r)
        except Exception as ex:
            logger.warning(f"Rel merge failed: {r.from_entity}->{r.to_entity} — {ex}")

    logger.debug(f"Merged {len(unique_entities)} entities, {len(relationships)} rels for chunk {chunk_id}")
    return len(unique_entities), len(relationships)
