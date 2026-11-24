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
| `uv run poneglyph llm check [--record]` | Prove the LLM wiring on synthetic input 1. Default: replay it from `eval/cassettes/` (no network). `--record`: **one live call** (billed on hosted providers) through the daily budget guard, saved as a cassette; prints tokens and cost |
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

## LLM layer

`poneglyph/llm/` holds one provider interface (`provider.py`) with two implementations: Anthropic
(official SDK, structured outputs) and Ollama (official client, JSON-schema format). Calls go
through `RecordReplay` (ADR 0022):
- `LLM_MODE=replay` (the default, and forced in tests) answers from cassettes in
  `eval/cassettes/` and never calls a model;
- `record` and `live` call the model through a budget guard that refuses once today's (UTC) spend
  could pass `LLM_DAILY_BUDGET_USD`. Every billed call is written to the `llm_calls` table.

The configured provider is local Ollama (`llama3.2:3b`), which costs nothing: Bedrock was blocked
on my AWS account and there's no Anthropic key yet
([ADR 0023](docs/decisions/0023-llm-local-ollama-after-bedrock-blocked.md)). To record or run
live, install Ollama, run `ollama pull llama3.2:3b`, and keep it serving on `OLLAMA_HOST`.
Replay needs none of that.

Model candidates and prices are in [ADR 0013](docs/decisions/0013-llm-provider.md), and in
`poneglyph/llm/pricing.py`. An Anthropic key, if used, goes in `.env` as `LLM_API_KEY` only.

## Decisions

Design decisions are recorded as ADRs: [docs/decisions/README.md](docs/decisions/README.md).
