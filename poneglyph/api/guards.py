"""ASGI middleware for POST /check: the per-client burst limit and the body-size check
(P21, ADR 0034).

It runs before FastAPI reads or parses the body, so a flood of requests (valid or not) costs
one dictionary lookup each, and a rate-limited request is refused with 429 whatever its body
is. Order: rate limit first (every request costs a token), then Content-Length. Bodies sent
without a Content-Length (chunked) are capped by Caddy's `request_body max_size` in production
(docs/runbook.md). The client's bucket key is left in scope["state"]["client_key"] for the
handler's per-client daily cap. Client addresses are never logged.
"""

from collections.abc import Sequence

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from poneglyph.api.client_ip import Network, bucket_key, client_address
from poneglyph.api.notices import error_response
from poneglyph.api.rate_limit import TokenBucketLimiter

GUARDED_PATH = "/check"


class CheckGuards:
    def __init__(
        self,
        app: ASGIApp,
        limiter: TokenBucketLimiter,
        trusted_proxies: Sequence[Network],
        max_body_bytes: int,
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.trusted_proxies = trusted_proxies
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != GUARDED_PATH or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        client = scope.get("client")
        peer = client[0] if client else "unknown"
        key = bucket_key(client_address(peer, headers.get("x-forwarded-for"), self.trusted_proxies))

        decision = self.limiter.take(key)
        if not decision.allowed:
            response = error_response(429, "rate_limited", decision.retry_after_seconds)
            await response(scope, receive, send)
            return

        length = headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > self.max_body_bytes):
            await error_response(413, "request_too_large")(scope, receive, send)
            return

        scope.setdefault("state", {})["client_key"] = key
        await self.app(scope, receive, send)
