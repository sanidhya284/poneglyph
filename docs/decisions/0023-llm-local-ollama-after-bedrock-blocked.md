# 0023. LLM via Bedrock with IAM was blocked on this account; local Ollama for now

- Status: Accepted
- Date: 2026-11-24
- Prompt: P11

## Context
- **No card, so no provider API key.** P11 first used the Anthropic API directly (ADR 0013's candidates), but no API key could be added, because there's no card to pay with.
- **The plan was Amazon Bedrock**, paid from the AWS free-plan credits on an existing account, with no provider key: a least-privilege IAM user (`poneglyph-dev`), a named AWS profile, and `.env` holding only the profile and region. The account's region is ap-southeast-2 (Sydney), where another of my projects already runs.
- **Claude Haiku 5.5 in Sydney:** not In-Region, so the call used the Global profile `global.anthropic.claude-haiku-5-5` (claims are public text with no personal data, so global routing is acceptable). Haiku 5.5 on Bedrock is billed through AWS Marketplace, and the model-access page lists "a valid payment method configured for AWS Marketplace purchases" as a prerequisite.
- **The AWS free plan** ends after six months or when the credits are used up, whichever comes first; for this account that is 7 Apr 2027 at the latest. The account then closes unless upgraded to a paid plan, which needs a card.
- **The gate:** one minimal call per model, on 2026-11-24, with the identity checked first (`arn:aws:iam::<aws-account-id>:user/poneglyph-dev`, not root). Both were refused, verbatim:
  - Haiku (`global.anthropic.claude-haiku-5-5`, bedrock-runtime): `PermissionDeniedError status 403`, `anthropic.claude-haiku-5-5 is not available for this account. You can explore other available models on Amazon Bedrock. For additional access options, contact AWS Sales at https://aws.amazon.com/contact-us/sales-support/`
  - Nova Lite fallback (`amazon.nova-lite-v1:0`, in-region Sydney): `ThrottlingException status 429`, `Too many tokens per day, please wait before trying again.` This was the account's first Nova call. Service Quotas marks that daily-token quota as not adjustable.
- Nothing was billed.

## Decision
- **The LLM runs locally through Ollama** (`llama3.2:3b`, the local candidate in ADR 0013), behind the same provider interface, record/replay and budget guard (ADR 0022). `.env` sets `LLM_PROVIDER=ollama`, `LLM_MODEL=llama3.2:3b`.
- **The Anthropic provider stays in the code** as a P12 comparison candidate, for whenever a key or a working hosted route exists.
- **The Bedrock code isn't kept.** `anthropic[bedrock]` went back to plain `anthropic`, dropping boto3 and botocore. The key-hygiene test still scans committed cassettes, eval reports and docs for AWS access-key shapes, since an AWS key was created during this step.

## Alternatives considered
- **Amazon Bedrock (Claude Haiku 5.5 or Nova Lite):** blocked, see the gate above. Unblocking means a card for Marketplace, or an AWS support case about a quota marked not adjustable.
- **Anthropic API directly:** needs a key, and paying for one needs a card.
- **Gemini free tier:** hosted and free without a card, but it needs a new provider module and a key, and its free-tier terms (rate limits, whether prompts are used for training) need checking first. A reasonable next candidate for the P12 comparison.
- **Ollama in Docker** (`ollama/ollama`, 3.43 GB for amd64): the same model runs inside Docker Desktop's VM with less RAM and still no GPU. The native app (233 MB) is simpler on this Intel Mac.

## Consequences
- Good:
  - P11 works today with no key, no card and no spend.
  - Cassettes, tests and CI stay offline and free (ADR 0022).
- Bad / accepted cost:
  - A 3B model on a 4-core CPU is slow (about 10 s for the wiring call) and likely less accurate than a hosted model; P12 measures by how much.
  - Production (P23) needs a server with enough RAM for the model, or a hosted provider by then.
  - The IAM user `poneglyph-dev`, its inline policy and access key still exist in AWS and grant permissions nothing uses; they should be deactivated and deleted.
- Revisit if:
  - the account gets a payment method (Bedrock or the Anthropic API become possible);
  - P12 shows `llama3.2:3b` misses the extraction accuracy bar;
  - the AWS free plan nears its end (7 Apr 2027).

## Evidence
None yet. The wiring call is recorded in `eval/cassettes/ollama/llama3.2_3b/`.

## In an interview
I tried the cheapest legitimate route to a hosted Claude model, AWS credits with a least-privilege IAM user, and gated it with one tiny call per model before writing any code. Both models were refused for account reasons, so I fell back to a local model behind the same interface, which kept the project moving at zero cost and leaves the provider a settings change once a hosted route works.
