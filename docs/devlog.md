# Devlog

One entry per playbook prompt, newest at the top. Claude Code drafts it and I edit it, especially "Problems" and "Learned", which are what interviewers ask about.

<!-- Copy this block for each entry -->
## YYYY-MM-DD · P<nn> — <title>
- **Done-when check:** <exact command> → <result, pasted, not summarised>
- **Changed:** <files / modules, one line>
- **Problems:** <what broke or surprised me, and how it was fixed>
- **Decisions:** <ADR numbers created or "none">
- **Learned:** <one Python/system concept, in my words>
- **Numbers:** <any measured value, with the report file it came from, or "none">

## 2026-11-21 · P01 — Scaffold the repo
- **Done-when check:** `cp .env.example .env && make up && docker compose ps && make lint && make test` →
  ```
  docker compose up -d --wait db
   Container poneglyph-db-1 Recreate 
   Container poneglyph-db-1 Recreated 
   Container poneglyph-db-1 Starting 
   Container poneglyph-db-1 Started 
   Container poneglyph-db-1 Waiting 
   Container poneglyph-db-1 Healthy 
  NAME             IMAGE                    COMMAND                  SERVICE   CREATED         STATUS                   PORTS
  poneglyph-db-1   pgvector/pgvector:pg16   "docker-entrypoint.s…"   db        6 seconds ago   Up 6 seconds (healthy)   127.0.0.1:5433->5432/tcp
  uv run ruff check . && uv run ruff format --check . && uv run mypy poneglyph
  All checks passed!
  27 files already formatted
  Success: no issues found in 10 source files
  uv run pytest -q
  .                                                                        [100%]
  1 passed in 0.01s
  ```
- **Changed:** pyproject.toml, uv.lock, .python-version, Makefile, docker-compose.yml, .env.example, .gitignore, README.md, data/raw/manifest.json, poneglyph/ package skeleton (8 subpackages + config.py, py.typed), tests/test_smoke.py, eval/ and scripts/ placeholders. Tooling: uv 0.13.9 installed via Astral's official installer (not Homebrew, see Problems) into ~/.local/bin; uv picked Python 3.12.16 (uv-managed, system 3.13 untouched). Dev deps resolved: ruff 0.17.6, mypy 2.4.1, pytest 9.2.0, pytest-cov 7.1.0.
- **Problems:** (1) `brew install uv` had no prebuilt bottle for this Intel Mac on macOS 26 and started building LLVM from source; stopped it and used Astral's installer instead. (2) `make up` failed with "Bind for 0.0.0.0:5432 failed: port is already allocated" because another project's container (chatplatform-postgres) holds 5432; made the host port configurable via `POSTGRES_PORT` in .env, default 5433. (3) Added `--wait` to `make up` so it returns only once the pg_isready healthcheck passes. (4) Ruff 0.17 also format-checks Python code blocks inside Markdown files (hence "27 files"), so a badly formatted snippet in docs can fail `make lint`. (5) Fixed (4) with `extend-exclude = ["*.md"]` in `[tool.ruff]`: `ruff config include` shows `*.md` is now in ruff's default include list, and docs are prose, not code, so lint should only fail on Python files; `ruff format --check` now reports 12 files (10 in poneglyph/, 2 in tests/).
- **Decisions:** none
- **Learned:**
- **Numbers:** none
