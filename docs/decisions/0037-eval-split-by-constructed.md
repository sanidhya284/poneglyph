# 0037. Eval metrics are also split by how each claim was constructed

- Status: Accepted
- Date: 2026-11-26
- Prompt: worksheet follow-up (after P18, ADR 0031)

## Context
- **ADR 0031** computes every eval metric overall and per `phrasing` (human, llm_assisted).
- **Dev claims will come from three sources** with different strengths as evidence:
  - claims built from the worksheet (`eval/claims/worksheet.md`): their expected verdicts are spec labels computed from the ADR rules, so they test extraction + matching + the engine end to end against the spec;
  - claims written by hand;
  - claims written blind by a friend, which stay the independent check.
- Mixing them in one accuracy figure would let the worksheet claims stand in for the blind ones.
- The claim files say which source each claim came from in an optional `constructed` field (`worksheet | hand_written | friend_written`).

## Decision
- **Every metric is also computed per `constructed`,** as four more groups next to `overall`, `human` and `llm_assisted`:
  - `constructed: worksheet`;
  - `constructed: hand_written`;
  - `constructed: friend_written`;
  - `constructed: unspecified`, for claim files without the field (today's synthetic set).
  All groups are always present, even when empty, so report shapes are stable and byte-identical replays still compare.
- **The per-claim table** in the markdown report gains a "Constructed" column.
- ADR 0031's other decisions are unchanged.

## Alternatives considered
- **A nested structure** (`metrics.phrasing.human`, `metrics.constructed.worksheet`): cleaner, but it changes the keys every existing consumer and test reads. Flat, prefixed group names are additive.
- **Splitting only by `constructed`, dropping `phrasing`:** the two answer different questions (who chose the facts vs who chose the words), so both stay.
- **Leaving out empty groups:** the report shape would then depend on the claim set, which makes reports harder to compare.

## Consequences
- **Good:** worksheet-built claims can't inflate the headline numbers unnoticed; the blind claims' accuracy is visible on its own.
- **Bad / accepted cost:** reports get four more sections, mostly empty until the dev claims exist.
- **Revisit if:** a fourth construction method appears, or reports get too long to read (then nest).

## Evidence
None yet.

## In an interview
Claims built from the spec worksheet and claims written blind measure different things, so the eval report never mixes them: every metric is shown per construction method as well as per phrasing. The blind set stays the independent check.
