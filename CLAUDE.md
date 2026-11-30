# Poneglyph

Checks claims about India against official statistics and shows the evidence.
Verdicts: SUPPORTED | CONTRADICTED | MISLEADING_WITHOUT_CONTEXT | NOT_VERIFIABLE.
NOT_VERIFIABLE means "stored sources can't settle it", never "false".

Current phase: Setup (P01-P05)

## Non-negotiable rules
1. The LLM does exactly two things: extract a claim into the Claim schema, and
   write an explanation from retrieved rows. It NEVER decides a verdict.
2. Verdicts are decided by pure Python in `poneglyph/verdict/` - no I/O, no LLM,
   fully unit-tested.
3. Every number in an explanation must appear in the evidence rows.
   `verify_numbers()` enforces this; a failure falls back to a templated explanation.
4. Never invent dataset values, table names, years, units or definitions.
   If a value is not in a file under `data/raw/`, it does not exist. Ask me.
5. Missing or ambiguous claim fields -> needs_clarification. Never guess.
6. `observations` rows are never updated or deleted. A revision is a new row.
7. Migrations are additive only (no drops/renames of columns in use).
8. Pasted claim text is untrusted. It goes only into fixed extraction calls with
   schema-validated output. Never into tool calls, SQL strings or file paths.
9. Never store raw claim text in query_log - only its SHA-256.
10. Test claim files (`eval/claims/test/`) may be CREATED once, before the lock, and only on
    my explicit instruction. Once `eval/locked.sha256` exists, never edit either: a change needs
    a commit whose message starts with "UNLOCK-TEST:" and a reason, as the CI check
    (`make test-lock`) enforces.

## Stack
Python 3.12, uv, FastAPI, Pydantic v2, SQLAlchemy 2 (typed, 2.0 style),
Alembic, PostgreSQL 16 + pgvector, pytest, ruff, mypy (strict on poneglyph/),
Docker Compose, Caddy, GitHub Actions.

## Layout
poneglyph/
  cli.py           `poneglyph` command (typer): ingest register, geographies, indicator-aliases, plfs, approved-synonyms, check, warm-examples
  config.py        settings from env (pydantic-settings)
  db/              models, session, repositories
  ingest/          one module per dataset + shared provenance code
  extract/         Claim schema, LLM extractor, rules baseline
  match/           alias matcher + approved synonyms (no vector matcher in v1, ADR 0046)
  verdict/         pure comparison + verdict logic
  explain/         explanation writer + verify_numbers
  llm/             provider interface, providers, record/replay
  pipeline.py      /check pipeline: extract, match, decide, explain, cite, log, cache
  api/             FastAPI app, routes (/health, /check), rate limit
  web/             public page: static/ (HTML/CSS/JS), /api/site-config, /api/eval-summary, examples + warm-up
  evaluation/      eval claim-file model, validator, new-claim scaffold, field accuracy
eval/              claims (dev/, test/), harness, reports/
scripts/           one-off tools (inspect files, etc.)
data/raw/          original downloaded files (gitignored), manifest.json committed
docs/decisions/    ADRs (NNNN-title.md), index in README.md
docs/datasets/     one note per dataset: licence, release, definitions, quirks
docs/devlog.md     one entry per playbook prompt

## Commands
make up          # docker compose up db
make doctor      # Docker running, db healthy, .env has PONEGLYPH_ENV, migration at head
make migrate     # alembic upgrade head
make test        # pytest on committed fixtures (-m "not fulldata"); no data/raw needed
make test-full   # every test, incl. @pytest.mark.fulldata ones that need data/raw
make lint        # ruff check . && ruff format --check . && mypy poneglyph
make check-shell # recipes run in bash -eu -o pipefail (a failing `cmd | tail` fails); CI runs it
make test-lock   # eval/claims/test matches eval/locked.sha256 (ADR 0006); CI also checks UNLOCK-TEST commits
make ingest      # ingest all datasets in data/raw/manifest.json
poneglyph llm check   # replay the LLM wiring check (add --record for ONE live call)
make new-claim   # scaffold eval/claims/dev/<id>.yaml for a GUIDE.md slot, then validate it
make field-accuracy  # per-field extraction accuracy (replay; ARGS="--examples eval/claims/synthetic --extractor llm|rules")
make verdict-coverage  # verdict engine tests + coverage of poneglyph/verdict (fails below 95%)
poneglyph check "<claim>"  # the /check pipeline from the command line (replay; --record for live)
make eval-smoke  # the claims in eval/claims/smoke.txt, replayed, no network
make eval        # dev split through the full pipeline (replay; ARGS="--record" = live, neuron pre-flight)
make eval-synthetic  # synthetic eval set (reports only in eval/reports/synthetic/)
make eval-gate   # replayed eval vs eval/baselines; fails on any flip (CI; also in make test)
make eval-baseline  # rewrite eval/baselines (commit with a reason)
make doctor DOCTOR_ARGS=--ci  # CI mode: no Docker Desktop / compose / .env checks
make prod-up     # production stack locally (Caddy on 127.0.0.1:8080; needs .env.prod), then migrate
make prod-migrate  # one-off alembic upgrade head in the prod image
make prod-ingest   # one-off ingest of data/raw (read-only mount) into the prod database
make prod-down   # stop the production stack (keeps its volume)

## How to work
- Before writing code for a non-trivial change, state the plan and the files
  you'll touch.
- Write the test first for anything in verdict/, match/ or explain/.
- A task is done only when `make lint test` passes.
- Read current observation values through the `latest_observations` view (ADR 0021).
  Query `observations` directly only when you need history (all revisions).
- Commit at the end of each playbook step, once its done-when check passes,
  with a message "Pnn: ...". Check that .env and .venv are not staged.
- Each playbook step goes on its own branch (`pNN-short-name`) cut from an
  up-to-date main, and lands through a PR whose description contains the
  done-when output. Merge only when CI is green, with a merge commit (not
  squash), then delete the branch and pull main.
- Keep diffs small. No new dependencies without saying why.
- When a design choice has a real alternative, write a short ADR in
  docs/decisions/.
- I'm new to Python: prefer plain, explicit code over clever code. Type everything.
- If something in these rules blocks the task, stop and tell me. Don't work around it.

## Documentation rules (a task is not done until these are done)
- docs/devlog.md: add an entry at the top for every playbook prompt, using
  the template in that file. Paste real output of the done-when check
  commands; long build or install logs may be trimmed to the result lines,
  with a note saying they were trimmed. Never summarise it. Leave "Learned"
  for me to fill in.
- docs/decisions/: any choice with a real alternative gets an ADR from
  0000-template.md, numbered next in sequence, and a row in README.md.
  Accepted ADRs are never edited; to change one, write a new ADR and set the
  old one's status to "Superseded by NNNN".
- ADR "Evidence" sections cite eval/reports/ files or say "None yet".
  Results numbers must cite a committed eval/reports file; facts about a
  dataset must cite its docs/datasets note. Never invent either.
- docs/datasets/<name>.md: update "Parsing gotchas" whenever ingestion code
  changes because of something in the source file.
- docs/runbook.md: update when deploy, backup or ops steps change.
- README.md architecture section and module docstrings must match the code.
  If you change behaviour, update them in the same commit.
- End every task by listing which docs you updated, or say "no docs
  affected" and why.
