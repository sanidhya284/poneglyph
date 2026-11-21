# Poneglyph

Poneglyph checks claims about India against official statistics and shows the evidence. An LLM
turns a pasted claim into a structured form and writes the explanation from retrieved rows, but
the verdict (SUPPORTED, CONTRADICTED, MISLEADING_WITHOUT_CONTEXT or NOT_VERIFIABLE) is decided
by plain, unit-tested Python. NOT_VERIFIABLE means the stored sources can't settle the claim,
never that it is false.

**Status: under construction.**

## Commands

| Command | What it does |
|---|---|
| `make up` | Start PostgreSQL 16 + pgvector (`docker compose up -d db`) |
| `make down` | Stop containers (keeps the data volume) |
| `make migrate` | Apply database migrations (from P03) |
| `make test` | Run the test suite |
| `make lint` | `ruff check`, `ruff format --check`, `mypy` (strict on `poneglyph/`) |
| `make ingest` | Ingest datasets listed in `data/raw/manifest.json` (from P08) |
| `make validate-claims` | Validate eval claim files (from P05) |
| `make eval-smoke` | 20 claims, replayed LLM responses, no network (from P18) |
| `make eval` | Full dev set with a live LLM; costs money (from P18) |

Setup: `cp .env.example .env`, then `make up`. The database listens on `127.0.0.1:5433` by
default; change `POSTGRES_PORT` (and the port in `DATABASE_URL`) in `.env` to use another port.

## Decisions

Design decisions are recorded as ADRs: [docs/decisions/README.md](docs/decisions/README.md).
