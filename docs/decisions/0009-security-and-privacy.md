# 0009. Treat pasted text as untrusted; store no personal data; cap abuse and cost

- Status: Accepted
- Date: 2026-11-21
- Prompt: pre-build design (implemented P12, P17, P21)

## Context
Users paste arbitrary text that goes to an LLM (prompt-injection risk). A public endpoint invites abuse and could run up LLM costs. Statements about people carry defamation risk.

## Decision
- Pasted text goes only into fixed extraction calls with schema-validated output, and is never used in tool calls, SQL or file paths. Input length is capped.
- Per-IP token-bucket rate limit. Daily LLM cost cap in-app, plus a provider-side spending limit.
- query_log stores the SHA-256 of the claim, never the raw text. No accounts, no personal data.
- An out-of-scope guard returns a fixed response for claims about a person's character or crimes.
- The site states it is independent and not an official source. Output is numbers with sources only. Dataset licences are followed.

## Alternatives considered
- **Store raw claims for debugging**: useful, but it's personal-data risk for little gain. Eval claims cover debugging needs.
- **LLM-based moderation**: non-deterministic and itself injectable. A rule-based guard on extracted fields is predictable.

## Consequences
- Good: small attack surface; costs are bounded.
- Bad: hash-only logs make debugging real user failures harder, so I rely on the eval set.
- Revisit if: legitimate usage hits rate limits.

## Evidence
P12 injection tests, P21 rate-limit and scope tests.

## In an interview
The model's output is constrained to a schema, so injected text can at worst produce a wrong extraction. That gets caught downstream as no-match or needs-clarification. It can never produce a verdict.
