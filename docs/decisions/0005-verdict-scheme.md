# 0005. Four verdicts; "not verifiable" never means "false"; claims, not people

- Status: Accepted
- Date: 2026-11-21
- Prompt: pre-build design

## Context
A true/false checker forces a verdict even when the stored data can't settle the question, and an absence of evidence then reads as falsehood. Some claims are numerically right but framed to mislead. Claims about individuals carry defamation risk and aren't answerable from statistics.

## Decision
Verdicts: SUPPORTED, CONTRADICTED, MISLEADING_WITHOUT_CONTEXT, NOT_VERIFIABLE. NOT_VERIFIABLE means "the stored sources can't settle this". Missing or ambiguous claim fields produce "needs clarification", never a guess. Claims about a person's character or crimes are out of scope and get a fixed response. The service gives no opinions.

## Alternatives considered
- **True/False (+ unknown)**: can't express "right number, misleading framing".
- **Confidence score instead of labels**: harder to evaluate and easy to misread as probability of truth.

## Consequences
- Good: honest about coverage; NOT_VERIFIABLE recall becomes a first-class metric.
- Bad: MISLEADING needs explicit deterministic rules (separate ADR), and many real-world claims will be NOT_VERIFIABLE early on.
- Revisit if: users consistently need a verdict type the scheme can't express (track in failure analysis).

## Evidence
Eval reports: per-class precision/recall with counts.

## In an interview
The most dangerous output for a fact checker is a confident "false" that really means "I don't have the data". So that case gets its own verdict, and I measure recall on it.
