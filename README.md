# Poneglyph

Poneglyph checks claims about India against official statistics and shows the evidence. An LLM
turns a pasted claim into a structured form and writes the explanation from retrieved rows, but
the verdict (SUPPORTED, CONTRADICTED, MISLEADING_WITHOUT_CONTEXT or NOT_VERIFIABLE) is decided
by plain, unit-tested Python. NOT_VERIFIABLE means the stored sources can't settle the claim,
never that it is false.

**Status:** v1 is live at <https://poneglyph.dox-chat.in>. It checks claims against the
**Periodic Labour Force Survey (PLFS) 2025** only (ADR 0011, ADR 0047): the unemployment rate,
labour force participation rate and worker population ratio, by State/UT, sex, rural/urban, age
group and activity measure, by education level (India and each State/UT), and by social group
or religion (India only). Anything else comes back as NOT_VERIFIABLE.

**Results so far** (the page shows them the same way):
- **Held-out test set:** not run yet. Its 22 claims are built from
  `eval/claims/test-worksheet.md` (no fact shared with the dev set) and locked before they run
  (ADR 0006, ADR 0045).
- **Development set, 22 claims, used for tuning (failures found here were fixed), not an
  independent result:** 22/22 verdicts and 16/16 citations
  ([eval/reports/2026-11-27-eval-dev-llm-cloudflare.md](eval/reports/2026-11-27-eval-dev-llm-cloudflare.md)).
  The rules-only baseline gets 18/22 verdicts and 14/16 citations on the same claims
  ([eval/reports/2026-11-30-extractors-dev.md](eval/reports/2026-11-30-extractors-dev.md)).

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
| `uv run poneglyph ingest indicator-aliases` | Seed indicator aliases (lfpr, labour force participation rate, wpr, worker population ratio, unemployment rate) from the PLFS API labels and definitions (ADR 0027); part of `make ingest` |
| `uv run poneglyph ingest approved-synonyms` | Seed the user-approved synonyms (e.g. "jobless rate" → UR, "muslim" → Islam; ADR 0028); runs in `make ingest` after the PLFS ingest |
| `uv run poneglyph ingest plfs [--folder DIR]` | Ingest the PLFS LFPR/WPR/UR API files into `series` (dimension columns, ADR 0020) and `observations` (API and report-page locators). A newer release goes in its own folder; changed values become revision + 1 (ADR 0021) |
| `uv run poneglyph llm check [--record] [--claim-length]` | Prove the LLM wiring on one synthetic input (input 1, or the claim-length input). Default: replay it from `eval/cassettes/` (no network). `--record`: prints the worst-case cost, then makes **one live call** through the daily budget guard and saves it as a cassette; prints tokens, cost and (on Cloudflare) neurons |
| `make test` | Run the test suite on committed fixtures in `tests/fixtures/` (no `data/raw` needed) |
| `make test-full` | Run every test, including `@pytest.mark.fulldata` tests that need the full files in `data/raw` |
| `make lint` | `ruff check`, `ruff format --check`, `mypy` (strict on `poneglyph/`) |
| `uv run poneglyph warm-examples` | Run the public page's 4 examples through the /check pipeline so they're cached; prints the worst-case neurons first, then PASS/FAIL per example against its expected verdict (exit 1 on any FAIL) |
| `make test-lock` | The held-out test set (`eval/claims/test/`) matches `eval/locked.sha256` (ADR 0006); with `LOCK_ARGS="--range BASE..HEAD"`, a change after the lock also needs a commit starting `UNLOCK-TEST:` with a reason; in CI |
| `make check-shell` | proves recipes run in bash `-eu -o pipefail` (a failing `cmd \| tail` fails); in CI |
| `make ingest` | Register sources, load geographies and ingest PLFS (`poneglyph ingest register`, `geographies`, `plfs`); prints counts per indicator. Safe to rerun |
| `make validate-claims` | Validate eval claim files in `eval/claims/` (format: `poneglyph/evaluation/claim_file.py`; templates in `eval/claims/templates/`) |
| `make new-claim` | Interactive: pick a slot from `eval/claims/GUIDE.md`; writes `eval/claims/dev/<next id>.yaml` from the right template (verdict and the guide's fixed tag/rule pre-filled, nothing else) and validates it |
| `uv run python scripts/compare_extractors.py` | LLM vs rules extractor on the dev split at the verdict and citation level, offline (extract, match, decide; no explanation call). `--write-report` saves `eval/reports/<date>-extractors-dev.md`. Latest: LLM 22/22 verdicts, rules 18/22 (dev is the tuning set) |
| `make field-accuracy` | Per-field extraction accuracy on the dev claims, from replayed cassettes. `ARGS="--examples eval/claims/synthetic"` uses the 3 synthetic examples; `--extractor rules` scores the rules baseline; `--record` makes live calls (worst case printed first); `--write-report` saves to `eval/reports/` |
| `make verdict-coverage` | Verdict engine tests with line coverage of `poneglyph/verdict`; fails below 95% |
| `make eval` | Run the dev claims through the full `/check` pipeline (replay; `ARGS="--record"` for live calls with a neuron pre-flight, `--write-report` to save to `eval/reports/`, `--extractor rules` for the baseline) |
| `make eval-smoke` | The claims listed in `eval/claims/smoke.txt`, replayed (CI); refuses while the list is empty |
| `make eval-synthetic` | The synthetic eval set; reports only under `eval/reports/synthetic/`, marked SYNTHETIC |
| `uv run poneglyph check "<claim>" [--record]` | Run one claim through the `/check` pipeline and print the response JSON (replay by default; `--record` prints the worst case first) |
| `uv run poneglyph extract injections [--record]` | Run the 5 synthetic prompt-injection samples through the LLM extractor (replay by default) |

Setup: `cp .env.example .env`, then `make up && make migrate`. The database listens on `127.0.0.1:5433` by
default; change `POSTGRES_PORT` (and the port in `DATABASE_URL`) in `.env` to use another port.
The API listens on `127.0.0.1:8000`; `GET /health` reports API and database status.
`make test` needs the database running; it drops and recreates a separate test database for
each test that uses it. The name is per checkout, `poneglyph_<8 hex of the repo path>_test`, so
test runs in parallel worktrees don't collide (`tests/db_helpers.py`). The schema is described in
[ADR 0010](docs/decisions/0010-database-schema.md); models are in `poneglyph/db/models.py`.

## LLM layer

`poneglyph/llm/` holds one provider interface (`provider.py`) with three implementations: Ollama
(official client, JSON-schema format), Cloudflare Workers AI (REST `ai/run`, JSON mode) and
Anthropic (official SDK, structured outputs). Calls go through `RecordReplay` (ADR 0022):
- `LLM_MODE=replay` (the default, and forced in tests) answers from cassettes in
  `eval/cassettes/` and never calls a model;
- `record` and `live` call the model through a budget guard that refuses once today's (UTC) spend
  could pass `LLM_DAILY_BUDGET_USD`, or, on Cloudflare, once today's neurons could pass
  `CF_DAILY_NEURON_CAP` (8,000; the free allocation is 10,000). Every live call is written to the
  `llm_calls` table, with its neurons on Cloudflare; a failed live call records its worst case.

Providers ([ADR 0023](docs/decisions/0023-llm-local-ollama-after-bedrock-blocked.md),
[ADR 0024](docs/decisions/0024-production-llm-cloudflare-workers-ai.md)):
- **Local dev: Cloudflare Workers AI** (the `.env` default), capped at 2,000 neurons a day when
  `PONEGLYPH_ENV=dev` (`CF_DAILY_NEURON_CAP_DEV`). **Offline fallback: Ollama**
  (`LLM_PROVIDER=ollama`, `LLM_MODEL=llama3.2:3b`, $0): install Ollama, run `ollama pull
  llama3.2:3b`, and keep it serving on `OLLAMA_HOST`. The 3B model often fails the extraction
  schema (ADR 0013).
- **Production: Cloudflare Workers AI free tier** (live), pinned to
  `@cf/meta/llama-3.3-70b-instruct-fp8-fast`, with `CF_API_TOKEN` (a Workers AI-only token) and
  `CF_ACCOUNT_ID` in `.env`. Measured cost: [eval/reports/2026-11-24-cloudflare-neuron-cost.md](eval/reports/2026-11-24-cloudflare-neuron-cost.md).
- Replay needs neither.

Eval policy: every live response is recorded once; repeat runs replay. Re-recording needs
`--record`, which prints the worst-case cost before calling.

Model candidates and prices are in [ADR 0013](docs/decisions/0013-llm-provider.md), and in
`poneglyph/llm/pricing.py`. Keys and tokens go in `.env` only (`LLM_API_KEY`, `CF_API_TOKEN`) and are never logged.

## Claim extraction

`poneglyph/extract/` turns a pasted claim into a `Claim` (`claim.py`, ADR 0025): metric, place,
period and baseline period as written; a comparison; a number-only `value` with a separate `unit`
(`percent | percentage_points | count | other`); `approximate`; the four PLFS dimensions (null =
unstated); the population `group` as written (a social group, religion or education level,
ADR 0041); `out_of_scope`; and `needs_clarification` with a reason. It has no verdict field.
Prompt version `extract-v3`.
- `llm_extractor.py`: caps the length first (500 characters, no call past it), sends the claim
  only as a quoted JSON string after a fixed system prompt, retries once on invalid output
  (recorded failures replay too, ADR 0026), then needs clarification. Whether a claim needs
  clarification is decided by the code, not the model: a missing metric, place or period, and
  nothing else (ADR 0042). No field is ever defaulted.
- `rules_extractor.py` (P13): a baseline with the same interface, using regex, keywords and the
  `geography_aliases` table for places (the claim's own spelling is kept). No LLM. Deliberately
  simple, but not deliberately weak, so it is a fair comparison.
- Every extractor has the same `Extractor` interface, so the eval can compare them
  (`make field-accuracy ARGS="--extractor rules"`).
- `poneglyph/match/period.py` maps the ways a claim writes a PLFS period ("2025", "2025 calendar
  year", "January 2025 - December 2025", "2023-24") to the stored labels.

## Matching

`poneglyph/match/matcher.py` (ADR 0027) turns a claim's metric and place text into indicators
and geographies:
- aliases come only from the data (`geography_aliases`, including "India" from the report's
  Highlights; `indicator_aliases`, migration 0007) or from synonyms the user approved
  (`indicator_aliases` and `breakdown_aliases` with `added_by = user_approved`, ADR 0028);
- text is normalised and aliases are found as whole-word phrases, with one plural rule (a plain
  trailing "s"); several hits are kept as ambiguous, never collapsed;
- a vague place ("there", "the region", "North India") makes the claim need clarification; a
  specific place with no alias ("Mumbai") is a no-match, which becomes NOT_VERIFIABLE;
- breakdown series (education, social group, religion) are candidates only when the claim
  names that breakdown (`series_is_candidate`), in its metric or its `group` field (ADR 0041);
- there is no vector or embedding matcher in v1 (ADR 0046): a wording the aliases miss gets
  NOT_VERIFIABLE, and the fix is a reviewed synonym.

## Verdict engine

`poneglyph/verdict/` decides a claim against stored rows in pure Python: no database, network or
LLM imports (a test checks every module). `decide(claim, metric_match, place_match, rows,
tolerance)` returns the outcome, a reason code, the misleading rule if one fired, and the rows used
(the framing row first). Order (ADRs 0012/0016/0017/0018): NOT_VERIFIABLE → M1 → SUPPORTED →
M2–M6a (M6b disabled in v1) → CONTRADICTED.
- Unstated age, sector and sex mean the report's headline default; an unstated activity measure
  accepts ps+ss or CWS, and an unstated age accepts all ages or 15 and above.
- Tolerance (ADR 0014, split by ADR 0029): half a unit of the claim's own precision, capped at
  0.5 pp for SUPPORTED and 0.3 pp for the misleading rules; hedged claims ("about 7%") get
  min(0.5 pp, 5%), for SUPPORTED only. Settings: `VERDICT_SUPPORTED_CAP_PP`,
  `VERDICT_MISLEADING_CAP_PP`, `VERDICT_APPROX_BAND_PP`, `VERDICT_APPROX_REL`.
- Units: percent or none is compared; "points" for a right level is SUPPORTED (`unit_wording`);
  another unit is CONTRADICTED (`unit_mix`); a count is NOT_VERIFIABLE.
- Comparisons: above/below, highest/lowest among States/UTs, two places compared; changes across
  2025 are M1; ratios and stated differences are NOT_VERIFIABLE.
- Breakdown series take part only when the claim names the breakdown.
- `poneglyph/db/observations.py` (`rows_for`) reads the rows from `latest_observations`.

## Checking a claim: `POST /check`

`POST /check` with `{"claim": "..."}` (at most `MAX_CLAIM_CHARS`, default 500) runs `poneglyph/pipeline.py`:
cache → extract → match → `rows_for` → decide → explain → citations → `query_log` → cache
(ADR 0030). The response has the verdict, reason code, misleading rule, a 2–3 sentence
explanation (`explanation_source`: `llm` or `template`), the matched definition, a note when
"points" was used for a level, citations (publisher, title, URL, release label, report table
and page, period, place, definition, value) and `understood_as` (canonical values only).
- The explanation model (`poneglyph/explain/`) sees only canonical values from the database and
  the engine, never the pasted text or extracted wording; only SUPPORTED, CONTRADICTED and
  MISLEADING verdicts call it (`EXPLAIN_MAX_TOKENS=120`); everything else uses a template.
- `verify_numbers` checks every number in an explanation against the evidence (row values,
  periods, definitions, table and page, the claimed number, and code-derived gaps); a failure
  falls back to the template.
- `query_log` stores the claim's SHA-256 only; responses and the `response_cache` table hold no
  pasted or extracted text. The cache key includes the prompt versions, the model and a data
  fingerprint, so new data changes it.

Abuse guards (ADR 0034):
- **Per client** (IPv4 address, or IPv6 /64; `X-Forwarded-For` only from `TRUSTED_PROXIES`):
  - a burst of 5 then 6 a minute gives `429 rate_limited`, checked by middleware before the body is parsed;
  - 25 model-reaching checks per UTC day gives `429 daily_ip_limit` (cache hits don't count).
  - Both send `Retry-After`. The state is in memory, and no client address is stored or logged (uvicorn runs with `--no-access-log`).
- **Size:** a body over `4 × MAX_CLAIM_CHARS + 1024` bytes gets `413 request_too_large`; a claim over `MAX_CLAIM_CHARS` gets `422 claim_too_long`.
- **Daily model budget:** `503 daily_limit_reached` (cached claims are still answered).
- **Notices:** every `/check` response, errors included, carries `notices.independence` and `notices.personal_information`. The second says only what Cloudflare's Workers AI terms state (inputs not kept after the request, not used for training), with a link.

## Evaluation

`poneglyph/evaluation/harness.py` (ADR 0006, ADR 0031) runs claim files through the same pipeline as
`/check` (cache bypassed, nothing logged) and reports verdict accuracy, the confusion matrix,
per-class precision/recall with raw counts, NOT_VERIFIABLE recall, per-field accuracy, citation
and misleading-rule correctness, the explanation fallback rate, recorded latency p50/p95 and
neurons and cost per claim, each overall, split by `phrasing` (human / llm_assisted) and by
`constructed` (worksheet / hand_written / friend_written / unspecified; ADR 0037).
Replayed reports are byte-identical run to run and carry the git SHA, data hashes and prompt
versions; each run is also an `eval_runs` row. `--split test` needs `--i-know`. `--record`
refuses up front if the run's estimate could pass today's neuron cap (`--cap-override N` for a
deliberate one-off). The estimate is the recorded p95 × 1.5 once 10 calls of that kind are in
the ledger, else the worst case (ADR 0032); the per-call budget guard stays worst-case.
- **Citations** are checked against the claim file's expected rows: for SUPPORTED, the row the
  claim matched; for CONTRADICTED, the framing row; for MISLEADING, both (ADR 0031, ADR 0043).
- **Splits:** `eval/claims/dev/` (22 worksheet claims, the tuning set) and `eval/claims/test/`
  (the held-out set, locked by `eval/locked.sha256`; a change after the lock needs an
  `UNLOCK-TEST:` commit, ADR 0045). Any pipeline, prompt or scoring change after the lock means
  the test set is rerun, and the report says it was a rerun.
- `scripts/compare_extractors.py` compares the LLM extractor with the rules baseline offline.

## CI

`.github/workflows/ci.yml` (ADR 0033) runs on every pull request, with no secrets and no network,
against a `pgvector/pgvector:pg16` service container: `uv sync --locked`, `make check-shell`, `make lint`,
`alembic upgrade head` from empty, `make doctor` in CI mode (`DOCTOR_ARGS=--ci`: no Docker
Desktop, compose or `.env` checks), `make validate-claims`, `make test`,
`make verdict-coverage`, a production image build, `shellcheck deploy/deploy.sh` and
`make test-lock` (the test-set lock and `UNLOCK-TEST:` commits, ADR 0045). On `main`, a
`deploy` job follows (see Production).

`make test` includes the eval gate (`tests/test_eval_gate.py`). It replays the synthetic eval
set, and the smoke set once `eval/claims/smoke.txt` lists ids, through the full pipeline on the
committed PLFS fixtures. It fails on any flip against `eval/baselines/<set>.json`: a change in a
claim's outcome, reason, misleading rule or citation correctness, or a claim added or removed.
It runs under the test suite's socket block, so a live call fails it. To accept a deliberate
change, run `make eval-baseline` and commit the baseline with a reason. Smoke claims may only cite
places that are in the fixtures; `scripts/make_test_fixtures.py` adds them.

## Production

The `Dockerfile` has a `dev` stage (the dev compose file) and a `prod` stage: non-root (uid
10001), no uv and no dev dependencies, uvicorn with `--no-access-log --no-proxy-headers`
(ADR 0036). `docker-compose.prod.yml` runs it on the Dox server (ADR 0035), at
`poneglyph.dox-chat.in`:
- **Traffic path:** Dox's Caddy (TLS) → Poneglyph's Caddy (`deploy/Caddyfile`: no access log,
  3,024-byte body cap) → api → Postgres.
- **Trusted proxies:** `TRUSTED_PROXIES` names exactly the two Caddys.
- **Memory limits:** caddy 64 MiB, api 256 MiB, db 256 MiB, with Postgres sized for that
  (`shared_buffers` 64MB, `max_connections` 30).
- **One-offs:** migrations and ingest are `make prod-migrate` and `make prod-ingest`.
- **Secrets** come from `.env.prod` at run time (copy `.env.prod.example`; gitignored).
- **Local trial:** `make prod-up` serves the stack on `http://127.0.0.1:8080`.
- **Server steps:** in `docs/runbook.md`.
- **Public page** (ADR 0040): `/` serves `poneglyph/web/static/` (plain HTML/CSS/JS, strict CSP,
  nothing loaded from another host). Its look is Dox's design tokens in an "analyst console"
  layout (ADR 0044; tokens in `docs/design/dox-tokens.md`). `/api/site-config` gives the notices, examples and optional
  links (GitHub links only when `SHOW_GITHUB_LINK` is true; `CONTACT_URL` in
  `docker-compose.prod.yml`). `/api/eval-summary` gives the newest non-synthetic **test** and **dev**
  reports, each or `pending`. The page shows the held-out test set first; the dev set is labelled
  "used for tuning (failures found here were fixed), not an independent result", with smaller numbers. `poneglyph warm-examples` caches the 4 examples and checks their verdicts.
- **Automated deploys** (ADR 0038): every push to `main` whose CI passes builds
  `ghcr.io/sanidhya284/poneglyph:<sha>` and deploys it over SSH. The deploy key can only run the
  root-owned `deploy/deploy.sh`, with one validated SHA. If `/health` isn't 200 within 60 s, it
  rolls back to the previous SHA and the job fails. Before building, the job checks that the
  server's installed `deploy.sh` has the same sha256 as this commit's, and stops if not
  (ADR 0039; reinstall command in `docs/runbook.md`).

## Decisions

Design decisions are recorded as ADRs: [docs/decisions/README.md](docs/decisions/README.md).
