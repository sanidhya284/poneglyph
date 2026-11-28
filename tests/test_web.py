"""The public page (ADR 0040): what it serves, what it never loads, and what it promises.

No database or LLM is needed: / and the two JSON endpoints read only settings and files.
"""

import html
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from poneglyph.api.app import create_app
from poneglyph.api.notices import INDEPENDENCE, PERSONAL_INFORMATION
from poneglyph.config import Settings
from poneglyph.web.examples import EXAMPLES
from poneglyph.web.routes import SECURITY_HEADERS, STATIC_DIR

UNUSED_DB = "postgresql+psycopg://nobody:nothing@localhost:1/none"
PAGE = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
CSS = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
JS = (STATIC_DIR / "app.js").read_text(encoding="utf-8")

# The only other hosts the page may link to (never load from): the data's publisher and terms,
# and Cloudflare's data-usage page quoted in the personal-information notice.
ALLOWED_LINK_HOSTS = {"www.mospi.gov.in", "developers.cloudflare.com"}


def client(**changes: Any) -> TestClient:
    return TestClient(create_app(Settings(database_url=UNUSED_DB, **changes)))


class TextOf(HTMLParser):
    """Collects the text inside elements with a given id (nested tags included)."""

    def __init__(self, element_id: str) -> None:
        super().__init__()
        self.element_id = element_id
        self.depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.depth:
            self.depth += 1
        elif dict(attrs).get("id") == self.element_id:
            self.depth = 1

    def handle_endtag(self, tag: str) -> None:
        if self.depth:
            self.depth -= 1

    def handle_data(self, data: str) -> None:
        if self.depth:
            self.parts.append(data)


def text_of(element_id: str) -> str:
    parser = TextOf(element_id)
    parser.feed(PAGE)
    return " ".join("".join(parser.parts).split())


def test_root_serves_the_page_with_security_headers() -> None:
    response = client().get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<h1>" in response.text
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value
    assert "'unsafe-inline'" not in SECURITY_HEADERS["Content-Security-Policy"]


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("/static/style.css", "text/css"),
        ("/static/app.js", "javascript"),
        ("/static/favicon.svg", "image/svg+xml"),
    ],
)
def test_static_files_are_served_with_their_type(path: str, kind: str) -> None:
    response = client().get(path)
    assert response.status_code == 200
    assert kind in response.headers["content-type"]


def test_api_responses_also_get_the_security_headers() -> None:
    response = client().get("/api/site-config")
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_notices_on_the_page_are_the_api_notices_word_for_word() -> None:
    assert text_of("notice-independence") == INDEPENDENCE
    assert text_of("notice-personal") == PERSONAL_INFORMATION


def test_examples_on_the_page_are_the_examples_module() -> None:
    on_page = [
        " ".join(html.unescape(m).split())
        for m in re.findall(r'<span class="tag">example</span>(.*?)</button>', PAGE)
    ]
    assert on_page == [example.text for example in EXAMPLES]
    assert all(len(example.text) <= 500 for example in EXAMPLES)


def test_the_page_loads_nothing_from_another_host() -> None:
    # No <script src>, <link href>, <img src>, CSS url() or fetch() to anything but this site.
    for text in (PAGE, CSS, JS):
        for attr_url in re.findall(r'(?:src|href)="([^"]+)"', text):
            if attr_url.startswith(("http://", "https://")):
                host = attr_url.split("/")[2]
                assert host in ALLOWED_LINK_HOSTS, attr_url
        assert not re.search(r"url\(\s*['\"]?https?:", text)
        assert not re.search(r"fetch\(\s*['\"`]https?:", text)
        assert "@import" not in text
    loaded = re.findall(r'<(?:script|link|img)[^>]+(?:src|href)="([^"]+)"', PAGE)
    assert loaded and all(url.startswith("/static/") for url in loaded)


def test_the_page_has_no_inline_script_or_style() -> None:
    assert not re.search(r"<script(?![^>]*\bsrc=)", PAGE)
    assert "<style" not in PAGE and " style=" not in PAGE
    assert not re.search(r"\son[a-z]+=", PAGE)  # no inline event handlers


def test_no_email_address_anywhere_on_the_site() -> None:
    for text in (PAGE, CSS, JS):
        assert "mailto:" not in text
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)


def test_github_links_are_hidden_by_default() -> None:
    links = client().get("/api/site-config").json()["links"]
    assert links == {"github": None, "decisions": None, "writeup": None, "contact": None}


def test_github_links_appear_when_the_setting_is_on() -> None:
    links = (
        client(show_github_link=True, writeup_url="https://example.org/w")
        .get("/api/site-config")
        .json()["links"]
    )
    assert links["github"] == "https://github.com/sanidhya284/poneglyph"
    assert links["decisions"].endswith("/blob/main/docs/decisions/README.md")
    assert links["writeup"] == "https://example.org/w"


def test_writeup_url_alone_does_not_show_while_github_links_are_hidden() -> None:
    links = client(writeup_url="https://example.org/w").get("/api/site-config").json()["links"]
    assert links["writeup"] is None


def test_contact_link_comes_from_settings() -> None:
    url = "https://www.linkedin.com/in/someone"
    assert client(contact_url=url).get("/api/site-config").json()["links"]["contact"] == url


def test_site_config_carries_the_notices_examples_and_cap() -> None:
    body = client(max_claim_chars=321).get("/api/site-config").json()
    assert body["notices"] == {
        "independence": INDEPENDENCE,
        "personal_information": PERSONAL_INFORMATION,
    }
    assert body["examples"] == [example.text for example in EXAMPLES]
    assert body["max_claim_chars"] == 321


# --- colour contrast (WCAG AA: 4.5:1 for normal text) ----------------------------------------


def css_variables(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", block))


def luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


# Every text colour on every background it's used on (the Dox token names, ADR 0044).
PAIRS = [
    *[
        (fg, bg)
        for bg in ("paper", "surface", "sunken")
        for fg in ("ink", "ink-2", "accent", "error")
    ],
    ("ink", "accent-soft"),
    ("accent", "accent-soft"),
    ("accent-ink", "accent"),
    ("warn-ink", "warn-bg"),
    ("warn-ink", "surface"),
    ("ink-2", "warn-bg"),
]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_text_colour_pair_meets_aa_contrast(theme: str) -> None:
    # Dark is the base :root (as in Dox); light overrides it under prefers-color-scheme: light.
    dark_block = CSS.split("@media (prefers-color-scheme: light)")[0]
    light_block = CSS.split("@media (prefers-color-scheme: light)")[1].split("\n}\n")[0]
    colours = css_variables(dark_block)
    if theme == "light":
        colours |= css_variables(light_block)
    assert {fg for fg, _ in PAIRS} | {bg for _, bg in PAIRS} <= set(colours)
    for fg, bg in PAIRS:
        ratio = contrast(colours[fg], colours[bg])
        assert ratio >= 4.5, f"{theme}: --{fg} on --{bg} is {ratio:.2f}:1"


def test_static_dir_holds_only_the_page_files() -> None:
    names = sorted(p.name for p in Path(STATIC_DIR).iterdir())
    assert names == ["app.js", "favicon.svg", "index.html", "style.css"]
