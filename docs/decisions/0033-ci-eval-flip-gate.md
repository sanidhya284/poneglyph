# 0033. CI on pull requests, with a replayed eval flip gate

- Status: Accepted
- Date: 2026-11-25
- Prompt: P20

## Context
- **What CI must do:** check every PR with no secrets and no network: lint, types, tests, verdict coverage and a replayed eval.
- **What CI has:** the committed fixtures (`tests/fixtures/plfs/`) and `data/raw/manifest.json`. It has no `data/raw/` and no `.env`.

## Decision
- **The workflow:** `.github/workflows/ci.yml` runs on `pull_request` with a `pgvector/pgvector:pg16` service. Its steps are `uv sync --locked`, `make lint`, `alembic upgrade head` (from empty), `make doctor` with `--ci`, `make validate-claims`, `make test` and `make verdict-coverage`.
- **The eval gate is a pytest test** (`tests/test_eval_gate.py`, marker `evalgate`):
  - It replays synthetic-eval, plus smoke once `smoke.txt` has ids, on the fixture DB.
  - It runs under the autouse socket block, which is the proof that no network is used.
- **A flip** is any change in a claim's outcome, reason, misleading rule or citation correctness, against `eval/baselines/<set>.json`. Added or removed claims also fail.
- **The baseline is written by the same test** (`make eval-baseline`) on the same fixture data, so the writer and the checker can't disagree.
- **Smoke places are pulled into the fixtures:**
  - `scripts/make_test_fixtures.py` keeps every place a smoke claim cites.
  - `make validate-claims` fails if a smoke claim cites a place the fixtures don't have.
- **Doctor `--ci`:** checks `PONEGLYPH_ENV` in the environment and `SELECT 1` on `DATABASE_URL` instead of Docker, the compose container and `.env`.

## Alternatives considered
- **A separate CLI gate:** it would have no socket block, so no proof of no network.
- **A baseline from the full local DB:** it could differ from CI's fixture DB.
- **Committing `data/raw`:** that folder is gitignored by design, and it would mean licence and size issues.

## Consequences
- Good: any result change needs a deliberate, reviewed baseline commit.
- Bad / accepted cost: the gate's data is the fixtures, not the full files; smoke claims widen the fixtures.
- Revisit if: the test-split lock check (P19) arrives, or the fixtures grow large.

## Evidence
None yet.

## In an interview
CI replays the whole pipeline from recorded model calls, under a socket block that fails any test reaching off the machine. Any change in a claim's verdict fails the PR until someone re-baselines on purpose.
