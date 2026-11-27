# 0041. A claim's population group gets its own extracted field

- Status: Accepted
- Date: 2026-11-27
- Prompt: dev eval follow-up (dev-0008)

## Context
The first dev eval (`eval/reports/2026-11-27-eval-dev-llm-cloudflare.md`, first run, merge
5a5ff72) got dev-0008 wrong: "The labour force participation rate among Scheduled Tribes across
India was 52.5 percent in 2025" was SUPPORTED by the spec but came out CONTRADICTED. The model
extracted `metric: "labour force participation rate"` and dropped the group, because the
`Claim` schema had nowhere to put it. The matcher only looked for breakdowns (ADR 0028) in the
metric text, so the claim was compared with the all-India headline (44.9). The matcher itself
already handled "Scheduled Tribes", "Muslims", "SC" and "graduates".

## Decision
`Claim` gets a required `group` field: the population group the statistic is about, as
written (a social group, religion or education level), or null. The extraction prompt asks
for it (`extract-v3`). `resolve()` adds any breakdown named in `group` to the metric match;
a group never adds an indicator, and a group named in both fields counts once.
`understood_as.group` shows the stored label ("social group: scheduled tribe"), never the
claim's words. Claim files get an optional `expected_fields.group` (null when absent).

## Alternatives considered
- **Prompt-only (keep the group inside `metric`):** no schema change, but one field would
  carry two things, and field accuracy couldn't tell a lost group from a wrong metric.
- **Scan the raw claim text for group words in Python:** bypasses the schema-validated
  extraction that is the only path for pasted text (CLAUDE.md rules 1 and 8).
- **Leave it as a known limitation:** the page lists social group, religion and education
  breakdowns as checkable, so a silent CONTRADICTED is a wrong answer, not a gap.

## Consequences
- Good: dev-0008 is SUPPORTED with the expected citation; dev verdict accuracy 20/22 → 21/22,
  citations 14/16 → 15/16 (`eval/reports/2026-11-27-eval-dev-llm-cloudflare.md`, this run).
  The synthetic eval stays 6/6 and the eval gate has no flips.
- Bad / accepted cost: a new prompt version invalidates every extraction cassette. All were
  re-recorded once (Cloudflare live, with the user's OK; Ollama locally), and the server's
  cached examples were re-warmed.
- Bad / accepted cost: the rules-baseline extractor doesn't read groups (always null).
- Revisit if: claims name two groups at once often (today that's BREAKDOWN_AMBIGUOUS).

## Evidence
`eval/reports/2026-11-27-eval-dev-llm-cloudflare.md` (this run; the first run's numbers are in
docs/devlog.md and git history).

## In an interview
The eval found it: one claim lost its group because my schema had no slot for it, so the
engine compared the wrong row and called a true claim false. I gave the group its own field
rather than hiding it in the metric text, so extraction accuracy for it can be measured too.
