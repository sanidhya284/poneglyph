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
| `make up` | Build and start PostgreSQL 16 + pgvector and the API; waits until both are healthy |
| `make down` | Stop containers (keeps the data volume) |
| `make doctor` | Check Docker is running, the db container is healthy, `.env` sets `PONEGLYPH_ENV`, and the database is at the migration head; prints one fix line on failure. `make test`, `test-full`, `ingest` and `migrate` run it first |
| `make api` | Run the API in the foreground with logs (dev image, reloads on code change) |
| `make migrate` | Apply database migrations (`alembic upgrade head` inside the api container) |
| `make reset-db` | **Dev only.** Delete the local database volume, start, migrate. Refuses unless `PONEGLYPH_ENV=dev` and `DATABASE_URL` is localhost |
| `uv run poneglyph ingest register` | Register every file in `data/raw/manifest.json` in `sources` (SHA-256 recomputed; a changed file or a reused path is refused) |
| `uv run poneglyph ingest geographies` | Load India and every State/UT from the PLFS API files, with levels and aliases (ADR 0019) |
| `uv run poneglyph ingest plfs [--folder DIR]` | Ingest the PLFS LFPR/WPR/UR API files into `series` (dimension columns, ADR 0020) and `observations` (API and report-page locators). A newer release goes in its own folder; changed values become revision + 1 (ADR 0021) |
| `make test` | Run the test suite on committed fixtures in `tests/fixtures/` (no `data/raw` needed) |
| `make test-full` | Run every test, including `@pytest.mark.fulldata` tests that need the full files in `data/raw` |
| `make lint` | `ruff check`, `ruff format --check`, `mypy` (strict on `poneglyph/`) |
| `make ingest` | Register sources, load geographies and ingest PLFS (`poneglyph ingest register`, `geographies`, `plfs`); prints counts per indicator. Safe to rerun |
| `make validate-claims` | Validate eval claim files in `eval/claims/` (format: `poneglyph/evaluation/claim_file.py`; templates in `eval/claims/templates/`) |
| `make eval-smoke` | 20 claims, replayed LLM responses, no network (from P18) |
| `make eval` | Full dev set with a live LLM; costs money (from P18) |

Setup: `cp .env.example .env`, then `make up && make migrate`. The database listens on `127.0.0.1:5433` by
default; change `POSTGRES_PORT` (and the port in `DATABASE_URL`) in `.env` to use another port.
The API listens on `127.0.0.1:8000`; `GET /health` reports API and database status.
`make test` needs the database running; it drops and recreates a separate `poneglyph_test`
database for each test that uses it. The schema is described in
[ADR 0010](docs/decisions/0010-database-schema.md); models are in `poneglyph/db/models.py`.

## Decisions

Design decisions are recorded as ADRs: [docs/decisions/README.md](docs/decisions/README.md).
