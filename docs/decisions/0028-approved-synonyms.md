# 0028. User-approved synonyms: seeded as listed, breakdown synonyms in their own table

- Status: Accepted
- Date: 2026-11-25
- Prompt: P14b

## Context
- **What ADR 0027 proposed:** a list of domain-knowledge synonyms (indicator wordings, religion demonyms, social-group abbreviations), to be seeded only after approval.
- **The approval:** the user approved that list as proposed on 2026-11-25.
- **Where they can live:** indicator synonyms fit `indicator_aliases` (migration 0007). Breakdown terms, though, are derived from `series.breakdown_value`, with no table of their own, so their synonyms need a place.

## Decision
- **The approved list is seeded exactly as proposed,** from code (`poneglyph/ingest/approved_synonyms.py`), with `added_by = user_approved`, by `poneglyph ingest approved-synonyms`. That runs in `make ingest` after the PLFS ingest, and is idempotent.
  - **Indicators:**
    - unemployment, jobless rate, joblessness → UR;
    - labour force participation, labor force participation (rate), participation rate → LFPR;
    - work participation rate, employment to population ratio → WPR.
  - **Breakdowns:**
    - hindu, muslim, christian, sikh → Hinduism, Islam, Christianity, Sikhism;
    - sc, st, obc, other backward classes → scheduled caste, scheduled tribe, other backward class.
  - **Not seeded,** as the proposal said: employment rate, workforce participation, dalit, adivasi, tribal, and "ur".
- **New table `breakdown_aliases`** (migration 0008, additive): alias → (breakdown type, stored label), with `added_by` checked.
  - The loader refuses a synonym whose label isn't a stored `series.breakdown_value`, so no category can be invented.
  - The matcher reads these synonyms alongside the labels.
- **Flags carried from the proposal,** accepted by the user:
  - "participation rate" can mean non-labour participation;
  - "work participation rate" is the Census term (same definition, different survey);
  - "sc" can mean Supreme Court; "st" can come from "St.";
  - "unemployment" and "joblessness" can mean counts, which the unit distinguishes.

## Alternatives considered
- **Storing breakdown synonyms in `indicator_aliases`:** it would mix two kinds of target in one table.
- **Keeping breakdown synonyms in code only:** the matcher's `from_session` couldn't see them, and every other alias lives in the database with a recorded source.
- **Seeding only the unflagged entries:** the user approved the list including its flags. The eval will show whether "st", "sc" or "participation rate" cause wrong matches.

## Consequences
- Good: everyday wording ("jobless rate", "Muslims", "OBC") now resolves, and every alias still has a recorded source and an approval.
- Bad / accepted cost: the flagged synonyms can match the wrong sense; that's measured, not assumed away.
- Revisit if: the dev-claim eval shows a wrong match caused by a flagged synonym.

## Evidence
None yet.

## In an interview
Synonyms go in only after a person approves a reasoned list, and breakdown synonyms can only point at categories that exist in the stored data. Contested terms like "Dalit" were left out on purpose, because they don't map one-to-one.
