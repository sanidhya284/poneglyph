# Poneglyph dev commands. Run `make <target>`.
# Targets that print "not implemented yet (Pnn)" are added in that playbook step.

# Every recipe runs in bash with -e (stop at the first failing command), -u (an unset variable is
# an error) and -o pipefail (a pipeline fails if any part fails, so `pytest | tail` can't hide a
# failure). `make check-shell` proves it; CI runs it.
SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
# GNU Make 3.81 (the one macOS ships) ignores .SHELLFLAGS; it has no "oneshell" feature, so put
# the same flags in SHELL itself there.
ifeq ($(filter oneshell,$(.FEATURES)),)
SHELL := /bin/bash -eu -o pipefail
endif

# Production stack (ADR 0036). Compose interpolates ${POSTGRES_*} from --env-file, so every
# prod target passes .env.prod (gitignored; copy .env.prod.example).
PROD = docker compose -f docker-compose.prod.yml --env-file .env.prod
EDGE_SUBNET = 10.89.0.0/24

.PHONY: prod-up prod-migrate prod-ingest prod-down prod-logs prod-check-env
.PHONY: check-shell pipefail-probe test-lock
.PHONY: up down api doctor migrate reset-db test test-full lint ingest eval-smoke eval eval-synthetic eval-gate eval-baseline validate-claims new-claim field-accuracy verdict-coverage

# CI passes DOCTOR_ARGS=--ci (no Docker Desktop or compose checks; see ADR 0033).
DOCTOR = uv run python -m poneglyph.doctor $(DOCTOR_ARGS)

up:  ## build and start db + api, wait until both are healthy
	docker compose up -d --build --wait

down:  ## stop containers (keeps the data volume)
	docker compose down

api:  ## run the api in the foreground with logs (starts db if needed)
	docker compose up --build api

doctor:  ## check Docker, the db container, .env and the migration head; one fix line on failure
	@$(DOCTOR)

migrate:  ## alembic upgrade head, inside the api container (run `make up` first)
	@$(DOCTOR) --skip-migration-check
	docker compose exec -T api alembic upgrade head

# DEV ONLY. Deletes the compose db volume (all local data), then recreates and migrates.
# The guard stops here unless BOTH: PONEGLYPH_ENV is exactly "dev", and DATABASE_URL
# points at localhost/127.0.0.1/::1 (see poneglyph/db/reset_guard.py).
reset-db:  ## DEV ONLY: wipe the local db volume, start, migrate
	uv run python -m poneglyph.db.reset_guard
	docker compose down -v
	$(MAKE) up
	$(MAKE) migrate

test:  ## run the test suite on committed fixtures (no data/raw needed)
	@$(DOCTOR)
	uv run pytest -q -m "not fulldata"

test-full:  ## run every test, including those that need the full raw files in data/raw
	@$(DOCTOR)
	uv run pytest -q

eval-gate:  ## replayed synthetic (+ smoke) eval vs eval/baselines; fails on any flip (also in `make test`)
	@$(DOCTOR)
	uv run pytest -q -m evalgate

eval-baseline:  ## rewrite eval/baselines from a replayed run on the fixtures; commit it with a reason
	@$(DOCTOR)
	UPDATE_EVAL_BASELINE=1 uv run pytest -q -s -m evalgate

verdict-coverage:  ## verdict engine tests with line coverage; fails below 95% (rule 2: fully unit-tested)
	uv run pytest -q tests/test_verdict_engine.py tests/test_verdict_tolerance.py tests/test_verdict_purity.py --cov=poneglyph/verdict --cov-report=term-missing --cov-fail-under=95

check-shell:  ## CI: a failing command piped into tail must fail its target (SHELL/.SHELLFLAGS above)
	@if $(MAKE) --no-print-directory -s pipefail-probe >/dev/null 2>&1; then \
		echo "FAIL  'false | tail' passed: recipes are not running with -o pipefail"; exit 1; \
	else \
		echo "ok    'false | tail' fails its target (pipefail is on)"; \
	fi

pipefail-probe:  # used only by check-shell: must FAIL
	@false | tail -n 1

test-lock:  ## test set matches eval/locked.sha256; LOCK_ARGS="--range BASE..HEAD" also needs UNLOCK-TEST: after the lock
	uv run python -m poneglyph.evaluation.lock $(LOCK_ARGS)

lint:  ## ruff lint + format check + mypy (strict on poneglyph/)
	uv run ruff check . && uv run ruff format --check . && uv run mypy poneglyph

ingest:  ## sources, geographies, indicator aliases, PLFS, approved synonyms (prints counts)
	@$(DOCTOR)
	uv run poneglyph ingest register
	uv run poneglyph ingest geographies
	uv run poneglyph ingest indicator-aliases
	uv run poneglyph ingest plfs
	uv run poneglyph ingest approved-synonyms

validate-claims:  ## validate eval claim files in eval/claims/dev and eval/claims/test (read only)
	uv run python -m poneglyph.evaluation.validate eval/claims

new-claim:  ## interactive: pick a GUIDE.md slot, scaffold eval/claims/dev/<id>.yaml, validate it
	uv run python -m poneglyph.evaluation.new_claim

field-accuracy:  ## per-field extraction accuracy (replay; ARGS="--examples eval/claims/synthetic --record")
	@$(DOCTOR)
	uv run python -m poneglyph.evaluation.field_accuracy $(ARGS)

eval-smoke:  ## the claims listed in eval/claims/smoke.txt, replayed (no network, no report)
	@$(DOCTOR)
	LLM_MODE=replay uv run python -m poneglyph.evaluation.harness --smoke

eval-synthetic:  ## the synthetic eval set (SYNTHETIC, reports only under eval/reports/synthetic/)
	@$(DOCTOR)
	uv run python -m poneglyph.evaluation.harness --claims eval/claims/synthetic-eval $(ARGS)

eval:  ## the dev split through the full pipeline (replay; ARGS="--record" for live, "--write-report" to save)
	@$(DOCTOR)
	uv run python -m poneglyph.evaluation.harness --split dev $(ARGS)

prod-check-env:
	@test -f .env.prod || { echo "FAIL  .env.prod is missing"; echo "      fix: cp .env.prod.example .env.prod, then fill in the secrets"; exit 1; }

prod-up: prod-check-env  ## production stack locally: build, start db+api+caddy, migrate (http://127.0.0.1:8080)
	@docker network inspect edge >/dev/null 2>&1 || docker network create --subnet $(EDGE_SUBNET) edge
	$(PROD) up -d --build --wait db api caddy
	$(MAKE) prod-migrate

prod-migrate: prod-check-env  ## one-off: alembic upgrade head in the prod image
	$(PROD) run --rm migrate

prod-ingest: prod-check-env  ## one-off: ingest data/raw (mounted read-only) into the prod database
	$(PROD) run --rm ingest

prod-down:  ## stop the production stack (keeps the pgdata-prod volume)
	$(PROD) down

prod-logs:  ## follow the production stack's logs
	$(PROD) logs -f --tail 100
