# Poneglyph dev commands. Run `make <target>`.
# Targets that print "not implemented yet (Pnn)" are added in that playbook step.

.PHONY: up down migrate test lint ingest eval-smoke eval validate-claims

up:  ## start the database container and wait until it is healthy
	docker compose up -d --wait db

down:  ## stop containers (keeps the data volume)
	docker compose down

migrate:  ## alembic upgrade head
	@echo "not implemented yet (P03)"

test:  ## run the test suite
	uv run pytest -q

lint:  ## ruff lint + format check + mypy (strict on poneglyph/)
	uv run ruff check . && uv run ruff format --check . && uv run mypy poneglyph

ingest:  ## ingest all datasets in data/raw/manifest.json
	@echo "not implemented yet (P08)"

validate-claims:  ## validate eval claim files
	@echo "not implemented yet (P05)"

eval-smoke:  ## 20 claims, replayed LLM responses, no network
	@echo "not implemented yet (P18)"

eval:  ## full dev set, live LLM (costs money)
	@echo "not implemented yet (P18)"
