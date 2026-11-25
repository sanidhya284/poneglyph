# DEV-ONLY image for the `api` compose service: runs uvicorn with --reload against
# source mounted from the host. Not for production (the multi-stage prod image is P22).
FROM python:3.12-slim

# uv binary, same version as used on the host.
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Install locked runtime dependencies first (cached unless pyproject/uv.lock change).
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Then the project itself (editable, so the mounted ./poneglyph is what runs).
# alembic.ini is not mounted; `make up` rebuilds the image when it changes.
COPY alembic.ini ./
COPY poneglyph ./poneglyph
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
# --no-access-log: uvicorn's access log records each client's IP and port; Poneglyph keeps no
# client addresses (ADR 0009, ADR 0034).
CMD ["uvicorn", "poneglyph.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
