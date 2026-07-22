"""
graph/neo4j/graph_retriever.py

Graph retrieval via Neo4j Cypher queries.
Strategies:
  1. Entity lookup — find node by name match
  2. Relationship traversal — follow edges from matched entity
  3. Comparison query — find COMPARES_WITH paths between products
  4. Feature lookup — find features for a loan product
  5. Full-text search — Neo4j FULLTEXT index search
"""
from __future__ import annotations
import re
from shared.models.schemas import GraphResult
from shared.config.settings import get_settings
from shared.utils.logging_utils import setup_logger
from graph.neo4j.client import run_query, is_connected

logger = setup_logger("graph_retriever")
settings = get_settings()

LOAN_PRODUCT_NAMES = [
    "Home Loan", "Personal Loan", "Car Loan",
    "Education Loan", "Loan Against Property",
]


def _detect_loan_products(query: str) -> list[str]:
    q_lower = query.lower()
    return [
        lp for lp in LOAN_PRODUCT_NAMES
        if lp.lower() in q_lower or lp.lower().replace(" ", "_") in q_lower
    ]


def _detect_intent_keywords(query: str) -> str:
    q = query.lower()
    if any(w in q for w in ["compar", "difference", "vs", "versus", "better"]):
        return "comparison"
    if any(w in q for w in ["document", "required", "need", "eligib"]):
        return "requirements"
    if any(w in q for w in ["rate", "interest", "fee", "emi", "tenure"]):
        return "features"
    if any(w in q for w in ["regulated", "govern", "rbi", "nhb"]):
        return "regulatory"
    return "general"


# ── Query builders ────────────────────────────────────────────────────────────

def _query_loan_features(loan_name: str) -> list[dict]:
    return run_query("""
        MATCH (lp:LoanProduct {name:$name})-[:HAS_FEATURE]->(f:Feature)
        RETURN lp.name AS entity, 'LoanProduct' AS entity_type,
               collect({feature:f.name, type:f.feature_type, value:f.value}) AS features,
               lp AS properties
        LIMIT 20
    """, {"name": loan_name})


def _query_loan_requirements(loan_name: str) -> list[dict]:
    return run_query("""
        MATCH (lp:LoanProduct {name:$name})-[:REQUIRES]->(r)
        RETURN lp.name AS entity, 'LoanProduct' AS entity_type,
               collect({requirement:r.name, type:labels(r)[0]}) AS requirements,
               lp AS properties
        LIMIT 20
    """, {"name": loan_name})


def _query_comparison(loan_a: str, loan_b: str) -> list[dict]:
    return run_query("""
        MATCH (a:LoanProduct {name:$la}), (b:LoanProduct {name:$lb})
        OPTIONAL MATCH (a)-[:HAS_FEATURE]->(fa:Feature)
        OPTIONAL MATCH (b)-[:HAS_FEATURE]->(fb:Feature)
        RETURN
            a.name AS entity,
            'comparison' AS entity_type,
            {
              loan_a: a.name, loan_b: b.name,
              a_tenure: a.max_tenure_years, b_tenure: b.max_tenure_years,
              a_max: a.max_amount_crore, b_max: b.max_amount_lakh,
              a_features: collect(DISTINCT fa.name)[..5],
              b_features: collect(DISTINCT fb.name)[..5]
            } AS properties
    """, {"la": loan_a, "lb": loan_b})


def _query_regulatory(loan_name: str) -> list[dict]:
    return run_query("""
        MATCH (lp:LoanProduct {name:$name})-[:GOVERNED_BY]->(rb:RegulatoryBody)
        RETURN lp.name AS entity, 'regulatory' AS entity_type,
               collect({body:rb.name, jurisdiction:rb.jurisdiction}) AS regulators,
               lp AS properties
    """, {"name": loan_name})


def _fulltext_search(query: str, limit: int = 5) -> list[dict]:
    try:
        results = run_query("""
            CALL db.index.fulltext.queryNodes('loan_product_search', $q)
            YIELD node, score
            RETURN node.name AS entity, labels(node)[0] AS entity_type,
                   score, node AS properties
            LIMIT $limit
        """, {"q": query, "limit": limit})
        return results
    except Exception:
        # Fulltext index may not exist in all Neo4j editions
        return []


def _generic_entity_lookup(query: str) -> list[dict]:
    words = [w for w in re.findall(r'\b[A-Za-z]{3,}\b', query)
             if w.lower() not in {"what","the","for","how","can","does","are"}]
    if not words:
        return []
    pattern = "|".join(words[:5])
    return run_query("""
        MATCH (n)
        WHERE any(label IN labels(n) WHERE label IN
              ['LoanProduct','Feature','Requirement','Document','RegulatoryBody'])
          AND n.name =~ $pat
        RETURN n.name AS entity, labels(n)[0] AS entity_type,
               n AS properties
        LIMIT 10
    """, {"pat": f"(?i).*({pattern}).*"})


# ── Main retrieval function ───────────────────────────────────────────────────

def retrieve_from_graph(query: str, top_k: int = None) -> list[GraphResult]:
    """
    Main entry point. Returns a list of GraphResult objects.
    Automatically selects the right Cypher strategy based on query intent.
    """
    if not is_connected():
        logger.warning("Neo4j not connected — skipping graph retrieval")
        return []

    top_k = top_k or settings.top_k_graph
    intent = _detect_intent_keywords(query)
    loan_products = _detect_loan_products(query)

    raw_results: list[dict] = []
    cypher_used = "none"

    if len(loan_products) >= 2 and intent == "comparison":
        raw_results = _query_comparison(loan_products[0], loan_products[1])
        cypher_used = "comparison"
    elif loan_products and intent == "requirements":
        raw_results = _query_loan_requirements(loan_products[0])
        cypher_used = "requirements"
    elif loan_products and intent == "regulatory":
        raw_results = _query_regulatory(loan_products[0])
        cypher_used = "regulatory"
    elif loan_products:
        raw_results = _query_loan_features(loan_products[0])
        cypher_used = "features"
    else:
        raw_results = _fulltext_search(query, top_k) or _generic_entity_lookup(query)
        cypher_used = "fulltext"

    graph_results = []
    for r in raw_results[:top_k]:
        props = r.get("properties", {})
        if hasattr(props, "items"):
            props_dict = dict(props)
        else:
            props_dict = {}

        rels = []
        for key in ["features", "requirements", "regulators"]:
            if key in r and r[key]:
                rels.extend(r[key] if isinstance(r[key], list) else [r[key]])

        graph_results.append(GraphResult(
            entity=str(r.get("entity", "")),
            entity_type=str(r.get("entity_type", "")),
            relationships=rels,
            properties=props_dict,
            cypher_query=cypher_used,
        ))

    logger.info(f"Graph retrieval: strategy={cypher_used} loans={loan_products} "
                f"results={len(graph_results)}")
    return graph_results
