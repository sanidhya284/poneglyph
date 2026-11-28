# Dox design tokens, for Poneglyph's redesign

Read-only from the Dox repo (`/Users/apple/MyFiles/Projects/Dox/chatplatform`, `main` at
`7a47ed4`). Dox calls the design **"Terminal night"**: dark first, near-black with an acid-green
accent, a light "paper terminal" variant, the system monospace font, square corners and 1 px
rules (`README.md` line 117; `docs/adr/0012-open-signup-and-guest-accounts.md`, Decision 11).
Every value below is copied from `frontend/src/styles.css` (line numbers given); nothing is
invented.

## Colour

| Token | Dark (default, l.8–26) | Light (`prefers-color-scheme: light`, l.38–56) | Used for in Dox |
|---|---|---|---|
| `--paper` | `#0c0f0d` | `#f3f1e8` | page background |
| `--surface` | `#121613` | `#fbfaf4` | windows, bars, panels |
| `--sunken` | `#090b0a` | `#e9e6da` | sidebar, recessed areas |
| `--line` | `#232b26` | `#d6d2c3` | every 1 px rule and border |
| `--ink` | `#d9e4dc` | `#131613` | body text |
| `--ink-2` | `#8b9a90` | `#565b53` | secondary text, hints, timestamps |
| `--accent` | `#8cff5a` | `#1d6e2b` | primary button, active tab, focus, "ok" |
| `--accent-ink` | `#0c0f0d` | `#ffffff` | text on the accent |
| `--accent-soft` | `#16261a` | `#dcebd9` | hover, notice background |
| `--error` | `#ff7a6b` | `#a3261b` | errors |
| `--warn-bg` / `--warn-ink` | `#2a2110` / `#ffcf7a` | `#f6ebc8` / `#5a4300` | warnings, tags |
| `--focus` | `#8cff5a` | `#1d6e2b` | focus outline |
| `--nick-0…5` | six hues | six hues | chat usernames only |

Contrast: Dox checks every text/background pair to WCAG AA in both themes with a test that parses
the stylesheet (`frontend/src/ui/__tests__/contrast.test.ts`). Poneglyph already has the same
kind of test (`tests/test_web.py`), so the new pairs below get checked the same way.

## Type
- **Family:** `--mono: ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, "Liberation Mono", "DejaVu Sans Mono", monospace` (l.27), used for everything (l.29). No web font, no CDN.
- **Base size:** 14px, line-height 1.55 (l.30–31); 13.5px under 640 px wide (l.204).
- **Scale used:** headline `clamp(1.6rem, 4.2vw, 2.6rem)`, line-height 1.15, weight 700, letter-spacing −0.02em (l.108); titles 1rem/700 (l.147); hints 0.86rem (l.92); small meta 0.8–0.82rem (l.135, l.148); tags 0.78rem (l.97); build info 0.72rem (l.195).
- **Numbers:** `font-variant-numeric: tabular-nums` (l.135, l.161).

## Space
No named scale; the values in use are **2, 4, 6, 8, 10, 12, 14, 16, 18, 22, 24, 32 px** (e.g. `.field` gap 4px l.87, `.stack` gap 14px l.91, `.window-body` padding 24px and gap 22px l.104, `.auth` padding 32px 16px l.105). Poneglyph will use the subset **4, 8, 12, 16, 24, 32 px**.

## Shape, depth and rules
- **Radius:** 0 everywhere (`* { border-radius: 0 }`, l.61).
- **Borders:** 1 px `var(--line)`; an active item gets a 2 px accent edge (`.chan.active` l.132, `.tab[aria-selected]` l.114, `.notice` l.94).
- **Shadows:** none, except a 2 px inset accent line on the focused composer (l.178). No gradients.
- **Focus:** `outline: 2px solid var(--focus); outline-offset: 1px` (l.67).

## Components
- **Button (`.cmd`, l.78–85):** 1 px `--line` border, transparent, padding 4px 10px; hover: `--accent-soft` background and accent border. **Primary (`.cmd-primary`):** accent background, `--accent-ink` text, bold. Quiet variant: no border, `--ink-2`.
- **Input (`.field`, l.87–90):** label above in `--ink-2`; the input has no box, only a 1 px bottom rule that turns accent on focus. The composer is a prompt line (`.composer`, l.172–178).
- **Card / window (`.window`, l.101–104):** 1 px `--line` border on `--surface`; a title bar (`.window-bar`) with a bottom rule and small `--ink-2` text; body padding 24px.
- **Tabs (l.111–114), notice (l.94), tag (l.97), banner (l.152–153).**
- **Icons:** none. Dox uses text instead: `[ ok ]`, `✓` / `✓✓`, `…`, bracketed commands (`AuthScreen.tsx` l.62–67; README l.117).

## Conflicts with Poneglyph's constraints, and what Poneglyph uses instead
| Dox | Conflict | Poneglyph |
|---|---|---|
| Fonts | none: system monospace, no CDN | the same `--mono` stack |
| Blinking caret (`.caret`, l.200) and line fade-in (`line-in`, l.159, l.185, l.198) | "no animation beyond subtle focus/hover" | dropped; only hover/focus colour changes, and none under `prefers-reduced-motion` |
| Button press nudge (`transform: translateY(1px)`, l.81) | motion | dropped |
| Acid-green `#8cff5a` as a large fill | "no playful colours" | kept as Dox's accent, but only for the primary button, focus, links and the Supported label; never as a large area |
| `--nick-0…5` (six hues) | playful, chat-only | not used |
| Terminal jokes (`tty1`, shell prompt, `[ ok ]`) | serious tone | not used; the plain text labels and square, ruled layout carry the family resemblance |

## Poneglyph-only additions (same family, contrast-tested in both themes)
Verdict labels are plain words in a 1 px bordered box. Colour only reinforces them, and every
colour comes from the Dox palette:
- **Supported:** `--accent`;
- **Contradicted:** `--error`;
- **Misleading without context:** `--warn-ink` on `--warn-bg`;
- **Not verifiable, Needs clarification, Out of scope:** `--ink-2`.
