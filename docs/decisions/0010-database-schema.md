# 0010. Database schema: exact numbers, append-only observations, period ranges

- Status: Accepted; partly superseded by 0046 (no P15 in v1)
- Date: 2026-11-21
- Prompt: P03

## Context
ADR 0002 puts official numbers in relational tables with provenance down to the cell of a hashed file. Verdicts are computed by comparing a claim's number with stored values (ADR 0003), and `verify_numbers()` checks every number in an explanation against evidence rows (ADR 0004). So the schema has to store values exactly as published, keep history when publishers revise figures, describe periods that aren't calendar years, and leave room for vector matching later without a destructive migration (CLAUDE.md rule 7).

Tables in this step: `sources`, `series`, `geographies` (+ `geography_aliases`), `observations`, `metric_aliases`, `query_log`. Eval tables come in P18.

## Decision
- **Values are `NUMERIC` with no precision/scale** (Python `Decimal`), never float. `query_log.cost_usd` is `NUMERIC(12,6)`.
- **`observations` is append-only with a `revision` number.** A publisher correction is a new row with `revision + 1`; uniqueness is on (series, geography, period_start, period_end, revision). Database triggers reject `UPDATE` and `DELETE` (row-level) and `TRUNCATE` (statement-level, which also blocks a `TRUNCATE … CASCADE` from a referenced table).
- **Periods are `period_start` + `period_end` (dates) + `period_label` (text as the source writes it)**, with `CHECK period_end >= period_start`, instead of a single year column.
- **Provenance is per observation: each row has its own `source_id`.** A series (e.g. one unemployment rate) spans several releases and source files, so `series` has no source link; a revision from a newer file cites that file.
- **The `metric_aliases` embedding column is deferred to P15**, but the migration already runs `CREATE EXTENSION IF NOT EXISTS vector`.
- Fixed value sets (geography level, verdict) are `TEXT` + `CHECK (… IN …)`, not Postgres ENUM types. Foreign keys are `ON DELETE RESTRICT`. Constraint names follow a naming convention so later migrations can refer to them.
- `query_log` stores `claim_sha256` only (ADR 0009); `verdict` is NULL when no verdict was reached, with the reason in `reason_code`.

## Alternatives considered
- **Float / double precision for values**: binary floats can't represent many decimals exactly (0.1 is stored as an approximation), so a stored value could differ in its last digits from the published one. That breaks exact comparison and `verify_numbers()`, which must find the source's digits in the evidence.
- **Update rows in place (upsert) on revision**: simpler queries, but an old verdict could no longer be reproduced from the data it was based on, and the record of what the publisher changed is lost.
- **`series.source_id` (or a nullable `first_source_id`)**: a series spans many files, so a single link is either redundant (the first source can be derived from `observations`) or ambiguous ("first" by release date or by ingest time?), and a stored copy can silently go stale when an older release is backfilled. If the document a definition was quoted from is needed later, a clearly named `definition_source_id` can be added additively.
- **Convention-only append-only (no trigger)**: relies on every code path and every manual SQL session behaving; the trigger makes a mistake fail loudly instead.
- **A single `year` integer**: Indian official data uses financial years (April–March), survey rounds that span months, and calendar years. A year can't represent these without guessing, and overlap or containment checks between a claim's period and a stored period would be ambiguous. Start/end dates make those checks deterministic; the label keeps the source's own wording for citations.
- **Add a `vector(n)` column now**: the dimension `n` depends on the embedding model, which is chosen in P15. Guessing it now would mean changing a column type later, which is not additive.
- **Postgres ENUM types**: values can be added but not removed or renamed; a CHECK constraint is easier to replace.

## Consequences
- Good: values are compared exactly; every row cites its file, table and cell; history is preserved and enforced by the database; P15 is a pure `ADD COLUMN`.
- Bad / accepted cost: "latest value" queries must pick the highest revision per key; `NUMERIC` arithmetic is slower than float (irrelevant at this data volume); dates must be derived from source period labels by each parser, which is extra parsing work; correcting a genuinely wrong ingested row needs a new revision rather than an edit.
- Revisit if: a source publishes periods that can't be expressed as a date range (e.g. undated estimates), or row removals from production stop being rare (see "Fixing bad data").

## Fixing bad data
- **Production: a wrong value is corrected by a new revision.** Insert a row with the same series, geography and period, `revision + 1`, and the source file it was correctly read from. The wrong row stays, so verdicts made from it can still be explained.
- **Development: run `make reset-db` and re-ingest.** It deletes the local compose database volume, recreates it and migrates. It refuses to run unless **both** checks pass: `PONEGLYPH_ENV` is explicitly `dev` (unset or any other value refuses; there is no default), **and** `DATABASE_URL` points at localhost. The host check alone isn't enough, because on a single-box server compose runs Postgres locally too, so production's `DATABASE_URL` can also say localhost. The server's `.env` must say `PONEGLYPH_ENV=prod`.
- **Removing rows from production needs a reviewed migration that names the rows** (by `id`), with the reason in the migration's docstring. Inside that migration's transaction it disables the append-only triggers, deletes exactly those rows, and re-enables the triggers. No other path (manual SQL, app code) may remove observations.

## Evidence
None yet.

## In an interview
Values are NUMERIC because a fact checker comparing 7.3 with 7.29999 is a bug, not a rounding detail. Observations are append-only with a revision number, enforced by triggers, so any past verdict can be reproduced from the exact rows it used. Periods are date ranges plus the source's label because Indian data mixes financial years, survey rounds and calendar years, and a single year column would force me to guess.
