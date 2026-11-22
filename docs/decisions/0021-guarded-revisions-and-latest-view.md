# 0021. Revisions only from a newer release; reads go through `latest_observations`

- Status: Accepted
- Date: 2026-11-23
- Prompt: P10

## Context
ADR 0010 makes `observations` append-only: a publisher's correction is a new row with `revision + 1`, and database triggers reject UPDATE, DELETE and TRUNCATE. The P08 ingester refused any changed value instead. P10 implements revisions.

Two questions:
- When is a changed value a correction?
- How do readers avoid seeing every revision?

## Decision
- **A changed value becomes a new row with revision = current + 1 only when the new file is a newer release** than the source of the current value: a later `retrieved_at` **and** a different `release_label`.
  - A changed value from the same source, from a later download with the same release label, or from an older release is **refused**. The message says to register the newer release under its own label.
  - An unchanged value from any source is skipped, never duplicated, so ingesting twice is a no-op.
- **A newer release lives in its own folder** under `data/raw/` with its own manifest entries, because registration refuses the same path with a different hash (P06). It's ingested with `poneglyph ingest plfs --folder <folder>`.
- **The view `latest_observations` (migration 0004)** returns the highest revision per series, geography and period (`DISTINCT ON … ORDER BY revision DESC`).
  - **All reads of current values go through it**, including the ingester's own comparison.
  - `observations` is queried directly only for history.
  - CLAUDE.md records this rule.

## Alternatives considered
- **Any changed value from a different file is a revision**: simple, but a silent change on the publisher's side, or a mis-registered older file, would quietly become the "current" figure without anyone naming the release.
- **Compare releases by `release_label` alone**: labels are free text and can't be ordered reliably.
- **Store an `is_latest` flag on observations**: it would need UPDATEs, which the append-only trigger forbids.
- **A materialised view**: faster at large sizes, but it must be refreshed after every ingest. A plain view over 16,470 rows is enough (`docs/datasets/plfs.md`).

## Consequences
- Good:
  - History is preserved, and every revision names the release that caused it.
  - Readers can't accidentally mix revisions.
  - Re-ingesting is safe.
- Bad / accepted cost:
  - A real correction published without a new release label must be registered by hand under a new label first.
  - The "newer" test depends on `retrieved_at` being recorded honestly in the manifest.
- Revisit if: a publisher issues corrections that keep the same release label, or the view becomes slow.

## Evidence
None yet. Behaviour covered by `tests/test_plfs_revisions.py`.

## In an interview
Corrections never overwrite anything: a changed number becomes revision 2, but only if it comes from a release someone has explicitly named as newer. Everything that reads current figures goes through one view that picks the highest revision, so history is kept without anyone having to remember to filter it.
