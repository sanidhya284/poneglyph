# 0036. Production image and stack: non-root multi-stage image, own Caddy behind Dox's, a small-box Postgres

- Status: Accepted
- Date: 2026-11-26
- Prompt: P22

## Context
- **Where it runs:** on the Dox server, a t3.small with 2 GiB (ADR 0035). Dox's Caddy (`chat-web`) already holds 80/443 and issues certificates; it will terminate TLS for `poneglyph.dox-chat.in`.
- **Memory:** 845 MB is available on that server. Poneglyph gets limits of api 256 MiB, Postgres 256 MiB and Caddy 64 MiB, and the sum of all limits already exceeds the RAM (ADR 0035).
- **Commitments from ADR 0034:**
  - no client address in any log;
  - a body-size cap that also covers chunked requests;
  - `X-Forwarded-For` trusted only from known proxies.
- **The dev image** (uvicorn `--reload`, uv in the image) isn't fit for production.

## Decision
- **One multi-stage `Dockerfile`:**
  - **`deps`** installs the locked runtime dependencies with uv (`--no-dev`).
  - **`dev`** is today's dev image; the dev compose file builds `target: dev`.
  - **`prod`** copies only `.venv`, `poneglyph/` and `alembic.ini` into `python:3.12-slim`:
    - it runs as uid 10001, with no uv, no tests or eval, and no dev dependencies;
    - `CMD`: uvicorn with `--no-access-log` (no client addresses) and `--no-proxy-headers`. That flag stops uvicorn rewriting the client from `X-Forwarded-For`, so `client_ip.py` decides it, once.
  - CI builds `--target prod` on every PR.
- **`docker-compose.prod.yml`: our own Caddy behind Dox's.**
  - **Traffic path:** client → Dox's Caddy (TLS) → `poneglyph-caddy` over an external `edge` network (`10.89.0.0/24`) → api over `internal` (`10.89.1.0/24`) → db.
  - **Our Caddy** (`deploy/Caddyfile`):
    - `admin off` and `auto_https off`;
    - no `log` directive, so access logging is off;
    - `request_body max_size 3024B`, which is `4 × MAX_CLAIM_CHARS + 1024`;
    - `trusted_proxies static 10.89.0.10`, Dox's Caddy only.
  - **Fixed proxy addresses:** our Caddy is `10.89.1.10` on `internal` and `10.89.0.20` on `edge`; Dox's Caddy joins `edge` at `10.89.0.10`. `TRUSTED_PROXIES=10.89.0.10,10.89.1.10` names exactly the two proxies.
  - **Ports and secrets:** only Caddy publishes a port, and only on `127.0.0.1:8080` for local testing; a server override removes it. The api and db publish nothing. Secrets come from `.env.prod` at run time (gitignored).
  - **One-offs:** migrations (`migrate`: `alembic upgrade head`) and ingest (`ingest`, with `data/raw` mounted read-only) are profile `tools` services, run by `make prod-migrate` and `make prod-ingest`. `make prod-up` creates `edge` if it's missing, starts db, api and caddy, waits for health, then migrates.
- **Postgres for a 256 MiB container on a shared box:**

| Setting | Value | Default | Why |
|---|---|---|---|
| `shared_buffers` | 64MB | 128MB | A quarter of the container limit, the usual ratio. The data is small: 16,470 observations from the full ingest. |
| `effective_cache_size` | 128MB | 4GB | A planner hint only. The OS cache available to this container is bounded by its 256 MiB limit, not 4 GB. |
| `work_mem` | 2MB | 4MB | Allowed per sort or hash per connection, so the worst case scales with connections (30 × 2MB = 60MB). The queries are small lookups by series. |
| `maintenance_work_mem` | 32MB | 64MB | Used by ingest index builds and VACUUM. 32MB is plenty for this data, and it stays inside the limit while a one-off runs. |
| `max_connections` | 30 | 100 | Each backend costs memory. The api holds three engines (the app's plus one per budget guard), each capped at `pool_size 5 + max_overflow 2` (`poneglyph/db/session.py`), so at most 21. That leaves room for migrate, ingest and psql. |

## Alternatives considered
- **Dox's Caddy straight to the api,** with no Caddy of our own: one hop and about 15 MiB less, but Poneglyph's ingress rules (no logging, body cap) would live in the Dox repo. Chosen against, 2026-11-26.
- **Trusting the whole `/24` subnets:** it would also trust each network's gateway (`.1`), which is where published-port traffic appears to come from. Fixed addresses trust exactly the proxies.
- **uvicorn's own `--proxy-headers` with `--forwarded-allow-ips`:** a second, separately configured place that decides the client address. One place (`client_ip.py`) is easier to test.
- **A separate production Dockerfile:** two files drifting apart. One file with stages shares the dependency layer.
- **Postgres defaults:** `shared_buffers` 128MB alone is half the container limit, and `max_connections` 100 invites memory spikes on a shared box.

## Consequences
- **Good:**
  - The production image runs as non-root and holds no dev tools (361 MB).
  - The stack used about 204 MiB in the local trial (caddy 14.6, api 129.5, db 60.1 MiB).
  - Spoofed `X-Forwarded-For` doesn't buy a new rate-limit bucket (checked through Caddy).
  - Neither the app nor Caddy writes client addresses.
- **Bad / accepted cost:**
  - The fixed `10.89.x` subnets must not clash with other Docker networks on the server; check with `docker network inspect` before creating `edge` (runbook).
  - Dox's Caddy has to join `edge` at `10.89.0.10`, a change on the Dox side (runbook safety steps, ADR 0035).
  - With `max_connections=30`, more than about 9 parallel slow requests would queue in the pool rather than fail; acceptable at 6 requests a minute per client.
- **Revisit if:**
  - the api or db approaches its 256 MiB limit under real traffic (check `docker stats` after P23);
  - data grows enough that queries spill to disk (`log_temp_files`);
  - Poneglyph moves off the Dox server.

## Evidence
None yet in `eval/reports/`. Local `make prod-up` checks are in the P22 devlog entry.

## In an interview
The production image is a non-root multi-stage build with no dev tools, and CI builds it on every PR. On a shared 2 GiB box, Poneglyph keeps its own small Caddy behind the existing one, so its privacy and size rules live in its own repo. Only the two proxy addresses are trusted for forwarded headers, and Postgres is tuned to fit a 256 MiB container, with the connection pool sized to stay under max_connections.
