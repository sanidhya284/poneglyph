# 0002. Official numbers live in structured tables; vector search only matches wordings

- Status: Accepted
- Date: 2026-11-21
- Prompt: pre-build design

## Context
Claims are about specific numbers (a metric, a place, a period, a value). Checking them requires exact values with their unit, definition and source location. A typical RAG setup chunks documents into text and retrieves by similarity. That can return a nearby number from the wrong year, state or definition, and nothing in the result would flag it.

## Decision
Ingest official releases into relational tables (sources, series, geographies, observations) with provenance: file SHA-256, release label, sheet/page and cell locator. Use pgvector only to map a claim's wording to a series (metric_aliases). The numbers themselves are always fetched by SQL.

## Alternatives considered
- **RAG over PDF text chunks**: fast to build. But the answer's correctness depends on retrieval luck, citations are fuzzy, and you can't compare numbers reliably.
- **Let the LLM read tables in-context**: expensive, non-deterministic, and still can't guarantee the right row.

## Consequences
- Good: exact, citable, reproducible answers; every number traces to a cell in a hashed file.
- Bad: each dataset needs a hand-written parser, so ingestion is the slowest part. Coverage grows slowly.
- Revisit if: never for the numbers. Vector matching itself is measured against alias matching in ablations (P26).

## Evidence
None yet. P26 ablation compares alias vs vector vs combined matching.

## In an interview
Similarity search is good at "which thing does this sentence mean". It's bad at "what is the exact value". So I use it only for the first job, and the value comes from a SQL lookup with a cell-level citation.
