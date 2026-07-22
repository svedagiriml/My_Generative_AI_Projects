// graph/schema/cypher_schema.cypher
// Run this once after starting Neo4j to set up constraints and indexes.

// ── Constraints (enforce uniqueness + create implicit indexes) ─────────────────
CREATE CONSTRAINT loan_product_name IF NOT EXISTS
  FOR (n:LoanProduct) REQUIRE n.name IS UNIQUE;

CREATE CONSTRAINT requirement_name IF NOT EXISTS
  FOR (n:Requirement) REQUIRE n.name IS UNIQUE;

CREATE CONSTRAINT document_name IF NOT EXISTS
  FOR (n:Document) REQUIRE n.name IS UNIQUE;

CREATE CONSTRAINT feature_name IF NOT EXISTS
  FOR (n:Feature) REQUIRE n.name IS UNIQUE;

CREATE CONSTRAINT regulatory_body_name IF NOT EXISTS
  FOR (n:RegulatoryBody) REQUIRE n.name IS UNIQUE;

CREATE CONSTRAINT chunk_id IF NOT EXISTS
  FOR (n:Chunk) REQUIRE n.chunk_id IS UNIQUE;

// ── Full-text search indexes for entity lookup ─────────────────────────────────
CREATE FULLTEXT INDEX loan_product_search IF NOT EXISTS
  FOR (n:LoanProduct) ON EACH [n.name, n.loan_type];

CREATE FULLTEXT INDEX feature_search IF NOT EXISTS
  FOR (n:Feature) ON EACH [n.name, n.description];

CREATE FULLTEXT INDEX requirement_search IF NOT EXISTS
  FOR (n:Requirement) ON EACH [n.name, n.description];

// ── Seed RegulatoryBody nodes (always present) ─────────────────────────────────
MERGE (:RegulatoryBody {name: "RBI", jurisdiction: "India"})
  ON CREATE SET n.description = "Reserve Bank of India — central banking authority";

MERGE (:RegulatoryBody {name: "NHB", jurisdiction: "India"})
  ON CREATE SET n.description = "National Housing Bank — regulates housing finance";

MERGE (:RegulatoryBody {name: "SEBI", jurisdiction: "India"})
  ON CREATE SET n.description = "Securities and Exchange Board of India";

// ── Seed core LoanProduct nodes ────────────────────────────────────────────────
MERGE (hl:LoanProduct {name: "Home Loan"})
  ON CREATE SET hl.loan_type = "secured", hl.max_tenure_years = 30,
                hl.min_amount_lakh = 5, hl.max_amount_crore = 10;

MERGE (pl:LoanProduct {name: "Personal Loan"})
  ON CREATE SET pl.loan_type = "unsecured", pl.max_tenure_years = 5,
                pl.min_amount_lakh = 0.5, pl.max_amount_lakh = 40;

MERGE (cl:LoanProduct {name: "Car Loan"})
  ON CREATE SET cl.loan_type = "secured", cl.max_tenure_years = 7,
                cl.min_amount_lakh = 1, cl.max_amount_lakh = 50;

MERGE (el:LoanProduct {name: "Education Loan"})
  ON CREATE SET el.loan_type = "secured_or_unsecured", el.max_tenure_years = 15,
                el.min_amount_lakh = 0.5, el.max_amount_crore = 1.5;

MERGE (lap:LoanProduct {name: "Loan Against Property"})
  ON CREATE SET lap.loan_type = "secured", lap.max_tenure_years = 15,
                lap.min_amount_lakh = 5, lap.max_amount_crore = 5;

// ── Cross-product comparison edges ────────────────────────────────────────────
MATCH (hl:LoanProduct {name:"Home Loan"}), (pl:LoanProduct {name:"Personal Loan"})
MERGE (hl)-[:COMPARES_WITH {axis:"tenure,rate,collateral"}]->(pl);

MATCH (hl:LoanProduct {name:"Home Loan"}), (cl:LoanProduct {name:"Car Loan"})
MERGE (hl)-[:COMPARES_WITH {axis:"tenure,rate,collateral"}]->(cl);

MATCH (pl:LoanProduct {name:"Personal Loan"}), (cl:LoanProduct {name:"Car Loan"})
MERGE (pl)-[:COMPARES_WITH {axis:"tenure,rate,amount"}]->(cl);

// ── Regulatory governance edges ────────────────────────────────────────────────
MATCH (hl:LoanProduct {name:"Home Loan"}), (rbi:RegulatoryBody {name:"RBI"})
MERGE (hl)-[:GOVERNED_BY]->(rbi);

MATCH (hl:LoanProduct {name:"Home Loan"}), (nhb:RegulatoryBody {name:"NHB"})
MERGE (hl)-[:GOVERNED_BY]->(nhb);

MATCH (pl:LoanProduct {name:"Personal Loan"}), (rbi:RegulatoryBody {name:"RBI"})
MERGE (pl)-[:GOVERNED_BY]->(rbi);
