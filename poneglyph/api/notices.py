"""Notices on every POST /check response, and the shape of /check error bodies (P21, ADR 0034).

The notices are added when a response is served, never stored in response_cache, so changing
their wording needs no cache flush.

The personal-information notice says only what Cloudflare's own terms say about Workers AI
(quoted in ADR 0034, read 2026-11-25): inputs are not retained after the request is processed,
and are not used to train AI models. Poneglyph calls the REST `ai/run` endpoint directly, with
no AI Gateway and no storage binding, so the terms' storage exceptions don't apply.
"""

from typing import Any

from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

CLOUDFLARE_DATA_USAGE_URL = "https://developers.cloudflare.com/workers-ai/platform/data-usage/"

INDEPENDENCE = (
    "Poneglyph is an independent project. It is not affiliated with MoSPI or the Government of "
    "India and is not an official source. Check the cited official figures before relying on them."
)
PERSONAL_INFORMATION = (
    "Don't paste personal information. Your text is sent to Cloudflare Workers AI to read the "
    "claim. Cloudflare says it does not keep inputs after processing the request and does not "
    f"use them to train AI models ({CLOUDFLARE_DATA_USAGE_URL}). Poneglyph keeps only a "
    "fingerprint (SHA-256) of your text, never the text itself."
)


class Notices(BaseModel):
    model_config = ConfigDict(frozen=True)

    independence: str
    personal_information: str


NOTICES = Notices(independence=INDEPENDENCE, personal_information=PERSONAL_INFORMATION)


def error_response(
    status_code: int, error: str, retry_after: int | None = None, **extra: Any
) -> JSONResponse:
    """A /check error body: {"error": ..., extra fields..., "notices": {...}}, plus a
    Retry-After header (whole seconds) when the client should wait."""
    content: dict[str, Any] = {"error": error, **extra, "notices": NOTICES.model_dump()}
    headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
    return JSONResponse(status_code=status_code, content=content, headers=headers)
