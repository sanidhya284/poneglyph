# 0001. Use an existing LLM; no model training in v1

- Status: Accepted
- Date: 2026-11-21
- Prompt: pre-build design

## Context
The project must ship in about six weeks, alongside job applications, with no GPU budget. The LLM's job is narrow: turn a sentence into structured fields and write a short explanation from given rows. There is no labelled training corpus of Indian statistical claims.

## Decision
Use an existing model, either a hosted API or a small local model via Ollama. No fine-tuning or training in v1. A small fine-tuned extraction model is on the phase-2 backlog.

## Alternatives considered
- **Fine-tune a small model for extraction now**: needs a labelled dataset I don't have yet. Six weeks is too short to also build a training pipeline. The eval set would leak into training data.
- **No LLM, rules only**: kept as a baseline (P13) so the LLM's value is measured, not assumed.

## Consequences
- Good: fast to build. Cost is per call and capped.
- Bad: depends on a provider or a local model's quality. Results are non-deterministic unless recorded.
- Revisit if: the rules baseline is close to the LLM on field accuracy, or hosted cost per claim becomes the bottleneck.

## Evidence
None yet. ADR on provider choice (P11) will add measured accuracy, latency and cost.

## In an interview
The model only does language understanding at the edges. That's a solved problem for existing models, so training would add cost and risk without addressing the real difficulty, which is correct data and correct comparison.
