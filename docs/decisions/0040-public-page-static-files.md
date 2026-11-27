# 0040. The public page is static HTML/CSS/JS served by the API, with pre-cached examples

- Status: Accepted
- Date: 2026-11-27
- Prompt: P24 (front end)

## Context
poneglyph.dox-chat.in served only `/health` and `POST /check`. It needs a page that someone
reviewing the project can open on a phone, understand quickly, and use to run a real check in
one click. Constraints: no framework, no build step, no CDN or third-party font, no tracking,
mobile-first, Lighthouse accessibility ≥ 95. The server has 256 MiB for the api container
(ADR 0036), and the daily Cloudflare budget is shared by every visitor (ADR 0034).

## Decision
- **One static page** (`poneglyph/web/static/`: index.html, style.css, app.js, favicon.svg), served
  by the same FastAPI app at `/` and `/static/*`. Two read-only endpoints feed it:
  - `/api/site-config`: notices, examples, the claim length cap, optional links;
  - `/api/eval-summary`: the newest non-synthetic eval report's headline numbers, else "pending".
- **A strict Content-Security-Policy** (`'self'` only, no inline script or style) on every response.
- **Four synthetic examples** whose facts and expected verdicts come from the synthetic eval set.
  `poneglyph warm-examples` runs them once on the server so they're cached, and checks each
  verdict (PASS/FAIL). A click then costs no LLM call and no per-client daily quota.

## Alternatives considered
- **A frontend framework or static-site generator:** a build step, a node toolchain in CI and
  the image, and far more code than one page needs.
- **Caddy serving the static files:** a second place to deploy and test. The api already sits
  behind Caddy, and the page needs two API endpoints anyway.
- **Server-side templates (Jinja2):** a new dependency to inject a few settings. The page reads
  them from `/api/site-config` instead, and stays a plain file that works with JS off (minus the
  links).
- **Hard-coded example results in the page:** cheaper, but they could drift from what the
  pipeline actually says. Cached responses are the pipeline's own output.

## Consequences
- Good: no new dependency (Starlette's `StaticFiles` ships with FastAPI). Tests assert that the
  page loads nothing from another host and runs no inline script; colour contrast is tested in
  both themes. No email address appears anywhere on the site.
- Good: the Results section can never show a number that isn't in a committed, non-synthetic
  report (`eval/reports/*.json`; the image copies `eval/reports` without `synthetic/`).
- Bad / accepted cost: a change to a prompt version, the model or the data fingerprint changes
  the cache key, so the examples become live calls until `warm-examples` is run again (runbook).
- Bad / accepted cost: the examples' text is in two places (index.html for no-JS, examples.py
  for the warm-up); a test keeps them identical.
- Revisit if: the site needs more than one page, or per-visitor state.

## Evidence
None yet. Lighthouse scores and the first warm run are in docs/devlog.md (P24).

## In an interview
It's one page, so I kept it one page: static files from the API process, a strict CSP, and
nothing loaded from anywhere else. The examples are real pipeline answers, cached once and
checked against their expected verdicts, so a one-click demo costs nothing and can't drift.
