# 0020. Series dimensions are columns, not encoded in the series code

- Status: Accepted
- Date: 2026-11-22
- Prompt: P08

## Context
A PLFS value is defined by its indicator, activity measure, age group, sex and sector. Some tables add a breakdown: education level, social group or religion (`docs/datasets/plfs.md`).

The verdict rules need to find "the same series except one dimension": M2 activity measure, M3 age group, M4 sector, M5 sex (ADR 0012, ADR 0016–0018). The unstated-dimension search needs the other values of the activity measure and age group. Before this ADR, `series` had only a free-text `code` and `name` (ADR 0010).

## Decision
- **Migration 0003 adds nullable columns to `series`:** `indicator`, `activity_measure`, `age_group`, `sex`, `sector`, `breakdown_type`, `breakdown_value`.
  - Their values are the shared vocabulary in `poneglyph/dimensions.py`, with CHECK constraints on each.
  - `breakdown_type` and `breakdown_value` are both set or both null.
- **One series per combination:** a unique index on all seven columns with `NULLS NOT DISTINCT`, so "no breakdown" counts as a value. It's partial (`WHERE indicator IS NOT NULL`), so series from future datasets without these dimensions don't collide.
- **`series.code` stays a human-readable label** (e.g. `plfs.ur.ps_ss.15-29.female.rural`), derived from the columns and never parsed.
- **Rule queries filter on columns:** a neighbour on dimension D is the same `WHERE` on every column except D.

## Alternatives considered
- **Encode dimensions in `code`** (e.g. `UR_PSSS_1529_F_R`) and parse it: the rules would depend on string parsing, the database couldn't check values, and a typo would create a silent new "dimension".
- **A separate dimension table (key/value per series):** flexible across datasets, but "same except one dimension" becomes a self-join with counting, which is harder to read and test. PLFS dimensions are known and few.
- **Breakdowns as extra rows with NULL meaning "total"** under a plain unique constraint: Postgres treats NULLs as distinct by default, so duplicate core series could be inserted. `NULLS NOT DISTINCT` (Postgres 15+) closes that.

## Consequences
- Good:
  - M2–M5 and the unstated-dimension search are plain SQL filters.
  - Invalid dimension values are rejected by the database.
  - Duplicates are impossible.
- Bad / accepted cost:
  - Columns are PLFS-shaped. Dataset B may need more columns (an additive migration) or will leave these null.
  - `breakdown_value` is the API's label (e.g. "scheduled caste"), not a controlled vocabulary yet.
- Revisit if: dataset B has dimensions that don't fit these columns.

## Evidence
None yet. Dimension values: `docs/datasets/plfs.md`.

## In an interview
The misleading rules ask "is there a series identical to this one except for, say, sex?" With dimensions as real columns that's one WHERE clause, the database rejects bad values, and a unique index makes duplicates impossible. Encoding them in a string would have meant parsing codes in the verdict logic.
