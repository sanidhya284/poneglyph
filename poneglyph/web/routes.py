"""The public page (ADR 0040): GET / and /static/*, plus two read-only JSON endpoints.

- GET /                  index.html (static; the page fetches the two endpoints below)
- GET /static/<file>     the CSS, JS and SVG beside it (Starlette StaticFiles)
- GET /api/site-config   the notices, the examples, the claim length cap and the optional links
- GET /api/eval-summary  the newest non-synthetic test and dev reports' headline numbers, each
                         or "pending" (test shown first; dev labelled as used for tuning)

Every response from the app also gets SECURITY_HEADERS (added in poneglyph/api/app.py): the
page loads nothing from any other host and runs no inline script.
"""

from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from poneglyph.api.notices import NOTICES, Notices
from poneglyph.config import Settings
from poneglyph.web.eval_summary import DEFAULT_REPORTS_DIR, SplitSummaries, split_summaries
from poneglyph.web.examples import EXAMPLES

STATIC_DIR = Path(__file__).resolve().parent / "static"

SECURITY_HEADERS = {
    # Only this origin; no inline script or style; no framing; forms post only here.
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), interest-cohort=()",
}


class Links(BaseModel):
    github: str | None
    decisions: str | None
    writeup: str | None
    contact: str | None


class SiteConfig(BaseModel):
    notices: Notices
    examples: list[str]
    max_claim_chars: int
    links: Links


def site_config(settings: Settings) -> SiteConfig:
    """What the page needs from settings. GitHub links only when SHOW_GITHUB_LINK is true."""
    show = settings.show_github_link
    github = settings.github_url.rstrip("/") if show and settings.github_url else None
    return SiteConfig(
        notices=NOTICES,
        examples=[example.text for example in EXAMPLES],
        max_claim_chars=settings.max_claim_chars,
        links=Links(
            github=github,
            decisions=f"{github}/blob/main/docs/decisions/README.md" if github else None,
            writeup=(settings.writeup_url or None) if show else None,
            contact=settings.contact_url or None,
        ),
    )


def add_web(app: FastAPI, settings: Settings, reports_dir: Path = DEFAULT_REPORTS_DIR) -> None:
    """Mount the page and its endpoints on `app`."""
    router = APIRouter()
    config = site_config(settings)

    @router.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8")

    @router.get("/api/site-config", response_model=SiteConfig)
    def get_site_config() -> SiteConfig:
        return config

    @router.get("/api/eval-summary", response_model=SplitSummaries)
    def eval_summary() -> SplitSummaries:
        return split_summaries(reports_dir)

    app.include_router(router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
