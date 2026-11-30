# Architecture Decision Records

One file per decision. Accepted ADRs are never rewritten. To change a decision, write a new ADR and mark the old one "Superseded by NNNN". Template: [0000-template.md](0000-template.md).

| # | Decision | Status | Date | Prompt |
|---|---|---|---|---|
| 0001 | [Use an existing LLM; no training in v1](0001-no-model-training.md) | Accepted | 2026-11-21 | design |
| 0002 | [Structured tables, vector only for wording](0002-structured-tables-not-rag.md) | Accepted | 2026-11-21 | design |
| 0003 | [LLM extracts/explains; code decides verdict](0003-code-decides-verdict.md) | Accepted | 2026-11-21 | design |
| 0004 | [Explanation numbers must be in evidence](0004-numbers-must-be-in-evidence.md) | Accepted | 2026-11-21 | design |
| 0005 | [Four verdicts; not verifiable is not false](0005-verdict-scheme.md) | Accepted | 2026-11-21 | design |
| 0006 | [Evaluation design](0006-evaluation-design.md) | Accepted | 2026-11-21 | design |
| 0007 | [Stack](0007-stack.md) | Accepted | 2026-11-21 | design |
| 0008 | [Hosting on AWS EC2](0008-hosting-aws-ec2.md) | Superseded by 0035 | 2026-11-21 | design |
| 0009 | [Security and privacy](0009-security-and-privacy.md) | Accepted | 2026-11-21 | design |
| 0010 | [Database schema: exact numbers, append-only observations, period ranges](0010-database-schema.md) | Accepted; partly superseded by 0046 | 2026-11-21 | P03 |
| 0011 | [First two datasets: PLFS 2025 annual (A); dataset B open](0011-dataset-choice.md) | Accepted (A); B closed for v1 by 0047 | 2026-11-21 | P04 |
| 0012 | [MISLEADING_WITHOUT_CONTEXT from a closed list of deterministic rules](0012-misleading-rules.md) | Partly superseded by 0016, 0014 | 2026-11-22 | P05 |
| 0013 | [LLM provider: hosted Claude (Haiku or Sonnet) vs local Ollama](0013-llm-provider.md) | Proposed | 2026-11-23 | P11 |
| 0014 | [Verdict tolerance: the claim's own precision with a 0.3 pp cap; a narrow hedge band; units and comparisons](0014-verdict-tolerance.md) | Partly superseded by 0029 | 2026-11-25 | P16 |
| 0015 | [Synchronous SQLAlchemy and plain `def` endpoints](0015-sync-database-access.md) | Accepted | 2026-11-21 | P02 |
| 0016 | [Refinements to misleading rules: chance-match metric and unstated-dimension search](0016-misleading-rules-refinements.md) | Partly superseded by 0017 | 2026-11-22 | P05 |
| 0017 | [Unstated dimensions mean the headline default; only the activity measure is searched](0017-unstated-dims-default-to-headline.md) | Partly superseded by 0018 | 2026-11-22 | P05 |
| 0018 | [An unstated age group accepts "all ages" or "15 years and above"](0018-unstated-age-accepts-15-plus.md) | Accepted | 2026-11-22 | P05 |
| 0019 | [Geography codes from the PLFS API; levels from the NFHS-6 table of contents](0019-geography-codes-and-levels.md) | Accepted | 2026-11-22 | P07 |
| 0020 | [Series dimensions are columns, not encoded in the series code](0020-series-dimensions-as-columns.md) | Accepted | 2026-11-22 | P08 |
| 0021 | [Revisions only from a newer release; reads go through `latest_observations`](0021-guarded-revisions-and-latest-view.md) | Accepted | 2026-11-23 | P10 |
| 0022 | [LLM calls: hash-keyed cassettes that never fall through, and a database spend ledger](0022-llm-record-replay-and-budget.md) | Accepted | 2026-11-23 | P11 |
| 0023 | [LLM via Bedrock with IAM was blocked on this account; local Ollama for now](0023-llm-local-ollama-after-bedrock-blocked.md) | Accepted | 2026-11-24 | P11 |
| 0024 | [Production LLM: Cloudflare Workers AI free tier; Ollama for local dev](0024-production-llm-cloudflare-workers-ai.md) | Proposed | 2026-11-24 | P11b |
| 0025 | [Claim schema and LLM extraction: strict numbers, quoted input, one retry, never default](0025-claim-schema-and-extraction.md) | Accepted | 2026-11-25 | P12 |
| 0026 | [Cassettes also record invalid-output failures, so retries replay deterministically](0026-failure-cassettes.md) | Accepted | 2026-11-25 | P12 |
| 0027 | [Alias matching: indicator aliases, whole-word phrases, vague vs unknown places, breakdown gating](0027-alias-matching.md) | Accepted | 2026-11-25 | P14 |
| 0028 | [User-approved synonyms: seeded as listed, breakdown synonyms in their own table](0028-approved-synonyms.md) | Accepted | 2026-11-25 | P14b |
| 0029 | [Split the SUPPORTED and misleading-rule tolerance bands](0029-split-tolerance-bands.md) | Accepted | 2026-11-25 | P16 refinement |
| 0030 | [Explanations from canonical values only; LLM only for verdicts with rows; a response cache in the database](0030-explanations-and-check-endpoint.md) | Accepted | 2026-11-25 | P17 |
| 0031 | [Eval harness: deterministic reports, eval_runs, a committed smoke list, synthetic runs kept apart](0031-eval-harness.md) | Partly superseded by 0032, 0037 and 0043 | 2026-11-25 | P18 |
| 0032 | [The record pre-flight estimates from recorded calls when there are enough](0032-preflight-estimate-from-recorded-calls.md) | Accepted | 2026-11-25 | P18 follow-up |
| 0033 | [CI on pull requests, with a replayed eval flip gate](0033-ci-eval-flip-gate.md) | Accepted | 2026-11-25 | P20 |
| 0034 | [Abuse guards on POST /check: in-memory per-client limits, checks before parsing, notices from the provider's own terms](0034-abuse-guards-on-check.md) | Accepted | 2026-11-25 | P21 |
| 0035 | [Host Poneglyph on the Dox instance, at poneglyph.dox-chat.in](0035-hosting-share-the-dox-instance.md) | Accepted | 2026-11-26 | hosting |
| 0036 | [Production image and stack: non-root multi-stage image, own Caddy behind Dox's, a small-box Postgres](0036-production-image-and-topology.md) | Accepted | 2026-11-26 | P22 |
| 0037 | [Eval metrics are also split by how each claim was constructed](0037-eval-split-by-constructed.md) | Accepted | 2026-11-26 | worksheet follow-up |
| 0038 | [Automated deploy: GHCR images by git SHA, a forced-command deploy key, health-gated rollback](0038-automated-deploy.md) | Accepted | 2026-11-26 | P23b |
| 0039 | [The deploy job refuses to run when the server's deploy.sh differs from the repo's](0039-deploy-script-drift-check.md) | Accepted | 2026-11-27 | hardening |
| 0040 | [The public page is static HTML/CSS/JS served by the API, with pre-cached examples](0040-public-page-static-files.md) | Accepted | 2026-11-27 | P24 |
| 0041 | [A claim's population group gets its own extracted field](0041-claim-group-field.md) | Accepted | 2026-11-27 | dev eval follow-up |
| 0042 | [The code, not the model, decides whether a claim needs clarification](0042-clarification-decided-by-code.md) | Accepted | 2026-11-27 | dev eval follow-up |
| 0043 | [A SUPPORTED citation is scored on the row the claim matched](0043-supported-citation-scored-on-matched-row.md) | Accepted | 2026-11-27 | dev eval follow-up |
| 0044 | [The public page uses Dox's design tokens, in an "analyst console" layout](0044-public-page-analyst-console.md) | Accepted | 2026-11-29 | UI phase B |
| 0045 | [Changing a locked test set takes an "UNLOCK-TEST:" commit, checked by CI](0045-test-set-unlock-commits.md) | Accepted | 2026-11-30 | test-set lock |
| 0046 | [v1 has no vector matcher (P15 dropped)](0046-no-vector-matcher-in-v1.md) | Accepted | 2026-11-30 | phase A |
| 0047 | [v1 checks PLFS 2025 only: NFHS-6 (dataset B) is not ingested](0047-no-nfhs-in-v1.md) | Accepted | 2026-11-30 | phase A |
