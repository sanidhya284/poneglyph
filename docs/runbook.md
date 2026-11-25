# Runbook

Operations notes. Deploy, backup and restore steps arrive with P23, P29 and P30; until then this
file holds the requirements those steps must meet.

## Notes for the production deploy (P23)

### Caddy in front of the API (ADR 0034)
- **Access logging must be off,** or configured to drop the remote IP and `X-Forwarded-For`. Poneglyph keeps no client addresses (ADR 0009), and the API already runs uvicorn with `--no-access-log`.
- **Cap request bodies** with `request_body { max_size … }` at `4 × MAX_CLAIM_CHARS + 1024` bytes (3,024 for the default 500). The API rejects a too-large `Content-Length` itself, but bodies sent chunked (no `Content-Length`) are only capped here.
- **Set `TRUSTED_PROXIES`** in the API's environment to Caddy's address on the compose network. Only then is `X-Forwarded-For` read for the per-client limits. Leave it empty if nothing sits in front of the API.
- **The API container needs the LLM settings** (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_MODE`, `CF_*`) in its environment at run time, never in the image. The dev compose file does this with `env_file: .env` (fixed after P21, when `/check` in the dev container failed with `LLMConfigError`). Production must do the same from the server's own env file.
