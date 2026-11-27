# Two images from one file (ADR 0036):
#   --target dev   the `api` service in docker-compose.yml: uvicorn --reload on mounted source.
#   --target prod  docker-compose.prod.yml: no uv, no dev dependencies, non-root.

# --- deps: locked runtime dependencies, then the project --------------------------------------
FROM python:3.12-slim AS deps

# uv binary, same version as used on the host.
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Install locked runtime dependencies first (cached unless pyproject/uv.lock change).
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Then the project itself.
COPY alembic.ini ./
COPY poneglyph ./poneglyph
RUN uv sync --frozen --no-dev

# --- dev: source is mounted over /app/poneglyph and uvicorn reloads on change -----------------
FROM deps AS dev
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
# --no-access-log: uvicorn's access log records each client's IP and port; Poneglyph keeps no
# client addresses (ADR 0009, ADR 0034).
CMD ["uvicorn", "poneglyph.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

# --- prod: only the virtualenv, the package and the migrations config -------------------------
FROM python:3.12-slim AS prod

# A fixed, unprivileged user; nothing in /app is writable by it.
RUN groupadd --system --gid 10001 poneglyph \
 && useradd --system --uid 10001 --gid poneglyph --no-create-home --shell /usr/sbin/nologin poneglyph

WORKDIR /app
COPY --from=deps /app/.venv /app/.venv
COPY --from=deps /app/poneglyph /app/poneglyph
COPY --from=deps /app/alembic.ini /app/alembic.ini
# The committed eval reports, for the page's Results section (/api/eval-summary, ADR 0040).
# .dockerignore keeps eval/ out except eval/reports, and never eval/reports/synthetic.
COPY eval/reports /app/eval/reports

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER 10001:10001
EXPOSE 8000
# --no-access-log: no client addresses in logs (ADR 0034).
# --no-proxy-headers: uvicorn must not rewrite the client from X-Forwarded-For; the app's
#   client_ip.py decides it, from TRUSTED_PROXIES (ADR 0034, ADR 0036).
CMD ["uvicorn", "poneglyph.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]
