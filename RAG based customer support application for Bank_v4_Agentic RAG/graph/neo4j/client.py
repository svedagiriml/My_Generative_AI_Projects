"""
graph/neo4j/client.py — Neo4j driver wrapper

Knowledge graph schema:
  Nodes:
    (:LoanProduct  {name, loan_type, max_amount, min_amount, max_tenure_years})
    (:Requirement  {name, requirement_type, value, description})
    (:Document     {name, doc_type, description})
    (:Feature      {name, feature_type, value, description})
    (:RegulatoryBody {name, jurisdiction})
    (:Chunk        {chunk_id, source, page, content_preview})

  Relationships:
    (:LoanProduct)-[:REQUIRES]->(:Requirement)       -- eligibility/docs
    (:LoanProduct)-[:HAS_FEATURE]->(:Feature)        -- interest rates, fees
    (:LoanProduct)-[:GOVERNED_BY]->(:RegulatoryBody)
    (:LoanProduct)-[:COMPARES_WITH]->(:LoanProduct)  -- comparison axis
    (:Requirement)-[:DOCUMENTED_IN]->(:Chunk)
    (:Feature)-[:DOCUMENTED_IN]->(:Chunk)
"""
from __future__ import annotations
from contextlib import contextmanager
from typing import Any
from neo4j import GraphDatabase, Driver
from shared.config.settings import get_settings
from shared.utils.logging_utils import setup_logger

logger = setup_logger("neo4j_client")
settings = get_settings()
_driver: Driver | None = None


def get_driver() -> Driver:
    global _driver
    if _driver is None:
        logger.info(f"Connecting Neo4j: {settings.neo4j_uri}")
        _driver = GraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
        )
        _driver.verify_connectivity()
        logger.info("Neo4j connected")
    return _driver


def close_driver():
    global _driver
    if _driver:
        _driver.close()
        _driver = None


@contextmanager
def get_session():
    driver = get_driver()
    session = driver.session(database=settings.neo4j_database)
    try:
        yield session
    finally:
        session.close()


def run_query(cypher: str, params: dict | None = None) -> list[dict]:
    with get_session() as session:
        result = session.run(cypher, params or {})
        return [dict(record) for record in result]


def is_connected() -> bool:
    try:
        get_driver().verify_connectivity()
        return True
    except Exception:
        return False


def node_count() -> dict:
    try:
        result = run_query("MATCH (n) RETURN labels(n)[0] AS label, count(n) AS count")
        return {r["label"]: r["count"] for r in result if r["label"]}
    except Exception:
        return {}
