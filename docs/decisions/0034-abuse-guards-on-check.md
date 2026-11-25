# 0034. Abuse guards on POST /check: in-memory per-client limits, checks before parsing, notices from the provider's own terms

- Status: Accepted
- Date: 2026-11-25
- Prompt: P21

## Context
- **What ADR 0009 promised:**
  - a per-IP token-bucket rate limit;
  - a capped input length;
  - a daily cost cap;
  - a statement that the site is independent;
  - no personal data kept.
- **What existed before P21:**
  - The daily neuron and dollar cap (ADR 0022, ADR 0024) returned 503, but no test drove it through the API.
  - `MAX_CLAIM_CHARS` from the environment was ignored at the API: the request model fixed 500 at import.
  - There was no rate limit and no notice.
- **Where it will run:** one API process on one box (ADR 0008; uvicorn with no `--workers`), behind Caddy in production (P23).
- **Logging:** uvicorn's default access log prints every client's IP and port.

## Decision
- **Two per-client limits, kept in the API process's memory** (`poneglyph/api/rate_limit.py`):
  - **a burst token bucket:** `RATE_LIMIT_BURST=5`, refilled at `RATE_LIMIT_PER_MINUTE=6`;
  - **a daily cap:** `RATE_LIMIT_PER_DAY=25` requests that reach the LLM, reset at 00:00 UTC like the neuron quota. Cache hits don't count, and neither do 413 or 422.
  - Each holds at most `RATE_LIMIT_MAX_CLIENTS=10000` keys, dropping the least recently seen first.
- **The client key** (`poneglyph/api/client_ip.py`):
  - **Which address:** the direct peer, unless that peer is in `TRUSTED_PROXIES`. Then it's the right-most `X-Forwarded-For` entry that isn't a trusted proxy, and a malformed entry falls back to the peer.
  - **IPv4:** keyed by the full address.
  - **IPv6:** keyed by its /64.
  - **IPv4-mapped IPv6:** counts as IPv4.
- **Checks before parsing:** a pure ASGI middleware on `POST /check` (`poneglyph/api/guards.py`) runs before FastAPI reads the body.
  - It applies the burst limit first: `429 rate_limited` with `Retry-After`. Every request costs a token.
  - Then the `Content-Length` check: above `4 × MAX_CLAIM_CHARS + 1024` bytes, `413 request_too_large`.
  - The handler then applies `MAX_CLAIM_CHARS` from settings (`422 claim_too_long`).
  - The daily cap is counted through a `before_llm` hook that `run_check` calls after a cache miss (`429 daily_ip_limit`, `Retry-After` until 00:00 UTC).
- **Nothing about clients is written anywhere:**
  - Keys live only in memory.
  - Refused requests write nothing to `query_log`.
  - uvicorn runs with `--no-access-log` (Dockerfile and dev compose).
  - The app's own log lines never contain the address (tested).
  - **In production, Caddy's access logging must be off,** or configured to drop the remote IP and `X-Forwarded-For` (`docs/runbook.md`, P23).
- **Notices on every `/check` response,** success or error: `independence` and `personal_information` (`poneglyph/api/notices.py`). They're added when serving and never stored in `response_cache`.
- **The personal-information notice says only what Cloudflare's own terms say** (read 2026-11-25):
  - Workers AI "Data usage", https://developers.cloudflare.com/workers-ai/platform/data-usage/ (page dated 2026-10-16):
    - "Cloudflare does not retain inputs or outputs after they are no longer needed to process the request and deliver the response"
    - "Cloudflare does not use Customer Content processed by Workers AI to train AI models."
    - The exceptions are content stored when you "enable logging or caching in AI Gateway or write Customer Content to application logs" or "use a Cloudflare storage service, such as R2, KV, Durable Objects, or Vectorize". None applies: Poneglyph calls the REST `ai/run` endpoint directly, with no AI Gateway and no storage binding.
  - Service-specific terms for the developer platform, https://www.cloudflare.com/service-specific-terms-developer-platform/ (updated 2026-09-28), "Cloudflare Workers AI; AI Gateway":
    - "Unless otherwise agreed, Cloudflare does not use any Customer Content to train generative AI tools."
    - The same section also says "Cloudflare does not reference or use any Customer Content except as needed to provide and improve the Services". "Improve" is broader than the Data usage page, so the notice claims nothing beyond retention and training.
  - **Not addressed by any page read:** human review of inputs. The notice says nothing about it.
  - **Not read:** the Data Processing Addendum and the enterprise terms.

## Alternatives considered
- **Limiter state in Postgres:** it survives restarts and would be shared by several workers, but it adds a database write to every request, floods included.
- **Limiter state in Redis:** a new service and dependency for one process.
- **The limit as a FastAPI dependency:** it runs after the body is parsed, so an invalid body would get 422 before the rate limit, and parsing a flood still costs work.
- **Keying IPv6 by the full address:** one host usually holds a whole /64 and could rotate through it.
- **Counting every request against the daily cap:** cache hits cost nothing, and a client fixing a too-long claim shouldn't lose its day.
- **Reusing the Gemini terms' wording** (ADR 0024): those are another provider's terms.

## Consequences
- Good:
  - A client gets at most 5 quick checks, then 6 a minute, and 25 model-reaching checks a day.
  - A flood costs a dictionary lookup per request and no database writes.
  - No client address is stored or logged by the app or uvicorn.
- Bad / accepted cost:
  - The limits reset on restart or deploy.
  - With more than one worker, each would keep its own counts.
  - Several users behind one NAT, or one IPv6 /64, share limits.
  - Chunked bodies with no `Content-Length` are capped only by Caddy (`request_body max_size`, P23).
  - The daily neuron cap (in Postgres) stays the real cost backstop.
- Revisit if:
  - the API runs more than one worker or instance;
  - legitimate users hit the limits (ADR 0009);
  - Cloudflare's Workers AI terms change: re-read them and update `notices.py` and this ADR in a new ADR.

## Evidence
None yet. Tests: `tests/test_rate_limit.py`, `tests/test_client_ip.py`, `tests/test_api_guards.py`, `tests/test_no_client_ip_in_logs.py`.

## In an interview
Rate limiting runs as ASGI middleware before the body is parsed. The state is in memory because there is one process, and the daily cost cap in Postgres is the real backstop. Clients are keyed by IPv4 address or IPv6 /64, behind a trusted-proxy rule so the forwarded-for header can't be spoofed. No client address is stored or logged anywhere, uvicorn's access log included. The privacy notice says only what the provider's terms actually state, and I quote them in the ADR.
