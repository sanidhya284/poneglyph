# 0045. Changing a locked test set takes an "UNLOCK-TEST:" commit, checked by CI

- Status: Accepted
- Date: 2026-11-30
- Prompt: test-set lock follow-up (CLAUDE.md rule 10 clarified)

## Context
ADR 0006 locks the held-out test files with `eval/locked.sha256` so they can't drift once
results depend on them. CLAUDE.md rule 10 said the files and the lock are never edited, which
left two gaps: who creates the test files the first time, and how legitimate additions (the
friend's blind claims) get in later without the rule simply being broken.

## Decision
- The test files are created once, before the lock, only on the author's explicit instruction.
- After the lock exists, any commit that touches `eval/claims/test/` or `eval/locked.sha256`
  must have a message starting with `UNLOCK-TEST:` and a reason.
- CI checks it: `poneglyph.evaluation.lock --range BASE..HEAD` runs on a pull request's commits
  and on each push to main, alongside the existing "files match the lock" check.

## Alternatives considered
- **Never change the test set:** the friend's claims would need a second test set and a second
  lock, and a correction could only be made by breaking the rule.
- **A reason in the devlog only:** nothing would stop an unlabelled edit; this makes the
  exception visible in `git log` and enforced by CI.

## Consequences
- Good: every change to the held-out set is labelled, has a reason and can be found with
  `git log --grep '^UNLOCK-TEST:'`.
- Good: any pipeline, prompt or scoring change after the lock still means the test set is rerun
  and the report says so (eval/claims/GUIDE.md); unlocking doesn't bypass that.
- Bad / accepted cost: CI's check job fetches the full history (the range needs it).
- Revisit if: the test set grows beyond hand-reviewed files.

## Evidence
None yet.

## In an interview
A test set you can quietly edit isn't held out. The lock catches any change; the UNLOCK-TEST
commit makes the rare legitimate change explicit and reviewable instead of forbidden.
