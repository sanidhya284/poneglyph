# 0044. The public page uses Dox's design tokens, in an "analyst console" layout

- Status: Accepted
- Date: 2026-11-29
- Prompt: UI phase B (redesign)

## Context
The first public page (ADR 0040) had its own look: a teal palette, rounded corners and a
system sans-serif font. Phase B asked for a more serious design that visibly belongs with the
author's other project, Dox. Dox's front end is "Terminal night": system monospace, square
corners, 1 px rules, no shadows, an acid-green accent in dark mode and a light "paper" variant
(tokens extracted, with sources, in `docs/design/dox-tokens.md`). The page's constraints still
apply: no framework, no CDN, no tracking, `textContent` only, Lighthouse accessibility ≥ 95,
and the notices and attribution unchanged.

## Decision
Use Dox's tokens unchanged (palette in both themes, type, the spacing subset, square corners,
1 px rules, focus outline), minus its motion and chat-only colours. Lay the page out as an
**analyst console**: Dox-style titled panels, with the input beside a dense key/value result
(claim, verdict, rule, basis, explanation), an evidence table and an always-visible "read as"
grid. Verdict labels are plain words in a 1 px box, with colour from the Dox palette as
reinforcement only. Chosen by the author from three prototypes on the same tokens
(`docs/design/prototypes/`, comparison in `docs/design/screenshots/compare-b-*.png`).

## Alternatives considered
- **(a) Institutional report:** numbered sections and tables, the most sober of the three, but
  the result sits halfway down the page and the layout doesn't echo Dox's panels.
- **(c) Clean fact-check card:** one calm column with the verdict first in the card; the
  easiest for a non-specialist, and the least like Dox.
- **Keep ADR 0040's look:** didn't match Dox, and its rounded, colourful style read as less
  serious than the content.

## Consequences
- Good: one visual family across both projects. Every text/background pair is AA in both
  themes, checked by `tests/test_web.py`, as Dox checks its own. Lighthouse (mobile) on the
  local build: performance, accessibility, best practices and SEO all 100, in light and dark
  (live numbers in docs/devlog.md).
- Good: the result is easier to audit at a glance (rule, basis and both rows side by side).
- Bad / accepted cost: monospace text is wider, so phones show the key/value grid stacked and
  the evidence table as two-column cards.
- Bad / accepted cost: Dox's acid green is bright; it is kept only for the primary button,
  focus, links and the Supported label.
- Revisit if: Dox's tokens change (update both, from `docs/design/dox-tokens.md`).

## Evidence
None yet (a design choice; the prototypes and screenshots are in `docs/design/`).

## In an interview
I matched the fact-checker to my other project's design system instead of inventing a second
one, and picked the console layout because it shows the evidence most directly: the rule, the
definition and both cited rows are visible together, which is the point of the tool.
