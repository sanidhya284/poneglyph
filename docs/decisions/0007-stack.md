# 0007. Stack: Python, FastAPI, PostgreSQL + pgvector, SQLAlchemy 2, Alembic

- Status: Accepted
- Date: 2026-11-21
- Prompt: pre-build design

## Context
This project leads a Python/AI version of my resume, so it should be in Python. I already know PostgreSQL well from Dox, and I need relational data plus vector search, ideally in one database.

## Decision
Python 3.12 with uv, FastAPI + Pydantic v2, PostgreSQL 16 + pgvector, SQLAlchemy 2 (typed), Alembic with additive-only migrations, pytest, ruff, mypy, Docker Compose, Caddy, GitHub Actions.

## Alternatives considered
- **Separate vector DB (Qdrant, Pinecone)**: a second service to run and back up, for a few hundred alias embeddings. Not worth it.
- **Spring Boot (my strongest stack)**: wouldn't show the Python skills this project is meant to demonstrate.
- **Django**: heavier than needed for a small JSON API.

## Consequences
- Good: one database for tables and vectors; typed Python close to my Java habits; FastAPI gives OpenAPI docs for free.
- Bad: I'm new to Python, so expect slower progress in Weeks 1-2.
- Revisit if: vector volume grows by orders of magnitude (not expected).

## Evidence
None needed beyond scale estimates; revisit with real row counts after ingestion.

## In an interview
pgvector lets me keep the numbers and the matching index in one Postgres, which also means one backup and one migration path. That's the right trade-off at a few hundred embeddings.
