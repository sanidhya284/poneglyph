# 0027. Alias matching: indicator aliases, whole-word phrases, vague vs unknown places, breakdown gating

- Status: Accepted
- Date: 2026-11-25
- Prompt: P14

## Context
- **What the matcher turns into data:** the extractor (ADR 0025) produces metric and place text as written. The verdict engine (P16) needs indicators, geographies and candidate series.
- **Why `metric_aliases` can't hold them:** it maps one alias to one `series_id` (migration 0001). Since ADR 0020, one indicator has many series (972 in total, one per dimension combination), so "unemployment rate" can't point at one series.
- **The national-alias gap:** the geography aliases had "all india" but no plain "india". The report itself writes "India" as a place in the Highlights (PDF page 19, e.g. "persons of age 15-29 years in India"; `docs/datasets/plfs.md`).
- **Why breakdowns need a gate:** breakdown series (education, social group, religion) widen any search across all 972 series. The chance-match rates in `docs/datasets/plfs-chance-match.md` assume they're excluded unless the claim names the breakdown (devlog P10 follow-up).
- **Extractor wording is loose:** the LLM writes metrics like "unemployment rate among young graduates", and a small model copied "there" into `place` (devlog P12).

## Decision
- **The "India" alias** is added through the geography loader (`NATIONAL_SPELLINGS`, with the page cited), not by hand-written SQL.
- **New table `indicator_aliases`** (migration 0007, additive): alias → indicator, unique per `(alias, indicator)`, with `added_by` in `plfs_data | user_approved`.
  - **Seeded only from the data:** the API `indicator` labels and the report's definitions. That gives `lfpr`, `labour force participation rate`, `wpr`, `worker population ratio` and `unemployment rate`.
  - **"ur" is excluded:** it's texting shorthand for "your".
  - `metric_aliases` stays untouched, for series-level wording in P15.
- **Matching** (`poneglyph/match/matcher.py`):
  - **How text is compared:** it's normalised as for the alias tables, and aliases are found as whole-word phrases. A match inside a longer match is dropped.
  - **Plural rule:** a text word with a plain trailing "s" also matches the alias word without it. No other stemming.
  - **Ambiguity is kept:** several indicators or geographies give `ambiguous`, with all of them kept and never collapsed. Two places plus a comparison word is a comparison claim; P16 decides from `comparison`.
  - **Places:** a fixed vague list (there, here, this/the state, the region, compass regions...) gives `vague`, so the claim needs clarification (`missing_place`). A specific place with no alias ("Mumbai") gives `no_match`, which becomes NOT_VERIFIABLE in P16.
  - **Breakdowns:** breakdown terms are the stored labels with their numbering dropped, plus the type names. "all" and "others" are too generic.
  - **The gate:** `series_is_candidate` admits a breakdown series only when the claim names its type or its value.
- **Synonyms come from domain knowledge, not from eval claims.** They're proposed below and seeded only after the user approves them, with `added_by = user_approved`. Wording from the dev or test claims is never turned into aliases without approval, so the eval can't be tuned to itself. Sex words ("women", "men") are dimensions, not aliases.

## Alternatives considered
- **Reusing `metric_aliases`** with a representative series per indicator: indirect, and an alias couldn't belong to two indicators.
- **Matching only the whole normalised string:** "unemployment rate among young graduates" would never match, and breakdown gating could never pass from the metric text.
- **Every place miss → needs clarification:** that would ask the user about real places the data doesn't cover, where the honest answer is "stored sources can't settle it".
- **General stemming:** it over-matches (e.g. "rated" → "rate"). A plain trailing "s" covers the common plurals.

## Consequences
- Good:
  - National claims phrased "in India" now resolve.
  - Vague places become questions, not guesses.
  - Breakdown series stay out unless named.
  - Every alias has a recorded source.
- Bad / accepted cost:
  - Everyday synonyms ("jobless rate", "Muslims", "OBC") don't match until approved.
  - Irregular plurals ("classes", "women") need explicit aliases.
  - Phrase matching can pick up an alias word used in another sense; the eval will show how often.
- Revisit if: P15's vector matcher covers wording better, or the dev claims show many misses on phrasing.

## Proposed synonyms (not seeded; awaiting the user's approval)
From general domain knowledge of Indian labour statistics, not from eval claims. Each would be stored with `added_by = user_approved`.

**Indicators**
| Synonym | → | Reason | Flag |
|---|---|---|---|
| unemployment | UR | the usual shorthand for the unemployment rate in news copy | also used for counts ("unemployment rose to 3 crore"); the unit tells them apart |
| jobless rate | UR | common headline synonym | |
| joblessness | UR | informal synonym | can mean a count, as above |
| labour force participation | LFPR | the rate named without "rate" | |
| labor force participation rate / labor force participation | LFPR | US spelling | |
| participation rate | LFPR | short form in labour articles | **contested**: outside labour topics it can mean school or voter participation |
| work participation rate | WPR | the Census term; its definition (workers / population) matches WPR's | **not identical**: Census and PLFS classify workers differently; same concept, different survey |
| employment to population ratio | WPR | the ILO term, defined like WPR | |
| employment rate | — | **not proposed**: often used loosely for 100 − UR, which is a different quantity | definition mismatch |
| workforce participation | — | **not proposed**: used for both LFPR and WPR | not one-to-one |

**Religion** (breakdown labels: Hinduism, Islam, Christianity, Sikhism)
| Synonym | → | Reason | Flag |
|---|---|---|---|
| hindu | Hinduism | demonym; the plural rule covers "Hindus" | |
| muslim | Islam | demonym; "Muslims" via the plural rule | |
| christian | Christianity | demonym; "Christians" via the plural rule | |
| sikh | Sikhism | demonym; "Sikhs" via the plural rule | |

**Social group** (labels: scheduled caste, scheduled tribe, other backward class)
| Synonym | → | Reason | Flag |
|---|---|---|---|
| sc | scheduled caste | standard abbreviation | a short token; low risk after normalisation, but "SC" can also mean Supreme Court |
| st | scheduled tribe | standard abbreviation | **risky**: "st" also comes from "1st" and "St." after normalisation |
| obc | other backward class | standard abbreviation | |
| other backward classes | other backward class | the usual plural; the plain-"s" rule doesn't cover "classes" | |
| dalit | — | **not proposed**: overlaps scheduled caste but isn't one-to-one (self-identification; includes groups not listed as SC) | contested |
| adivasi / tribal | — | **not proposed**: close to scheduled tribe but not one-to-one | contested |

Breakdown synonyms would need a small additive table (e.g. `breakdown_aliases`), because breakdown terms are currently derived from the series labels. That's decided when the list is approved.

## Evidence
None yet.

## In an interview
The matcher only knows names that appear in the data, plus synonyms a person approved, never wording copied from the test claims. It matches whole words with one tiny plural rule, keeps every candidate when the text is ambiguous, asks when the place is vague, and keeps breakdown series out unless the claim names them.
