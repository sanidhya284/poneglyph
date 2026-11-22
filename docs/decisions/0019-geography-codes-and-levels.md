# 0019. Geography codes from the PLFS API; levels from the NFHS-6 table of contents

- Status: Accepted
- Date: 2026-11-22
- Prompt: P07

## Context
`geographies` needs a stable code, a level (national / state / ut) and a parent for India and every State/UT in the PLFS data (ADR 0010). CLAUDE.md rule 4 forbids inventing any of these, so each must come from a file in `data/raw/`.

The PLFS API records carry only names. But the API endpoint that fills the eSankhyiki filter drop-downs returns a `state_code` for each of the 37 names, with 99 for All India. That response is saved as `data/raw/plfs/plfs_api_filters_lfpr_annual_calendar.json` and listed in the manifest.

Neither PLFS file says which entries are States and which are Union Territories; the report writes "State/UT" throughout. The NFHS-6 fact sheets' table of contents (PDF page 21) lists 27 entries under "STATE FACT SHEETS" and 8 under "UNION TERRITORY FACT SHEETS". Manipur is not in NFHS-6.

## Decision
- **Code** = `plfs_api_state_code:<state_code>` from the saved API response. The prefix says where the number comes from, so codes from another scheme can be added later without colliding.
- **Level:**
  - `national` for state_code 99.
  - Otherwise `state` or `ut` from the NFHS-6 table of contents. NFHS spells two names differently from the API: "NCT of Delhi" is API "Delhi", and "Dadra & Nagar Haveli and Daman & Diu" is API "Dadra & Nagar Haveli & Daman & Diu".
  - **Manipur = `state`, as confirmed by the user on 2026-11-22**, because no file we hold covers it.
- **Parent:** India for every State/UT; none for India.
- **Aliases** hold only spellings that occur in the PLFS API files or the PLFS report PDF, normalised by `poneglyph/match/normalise.py`. The PDF spellings are listed in `poneglyph/ingest/geographies.py` and the devlog (P06+P07).

## Alternatives considered
- **Local Government Directory (LGD) or Census state codes**: the standard national codes, but no file in `data/raw/` provides them. Adding them needs a download and a source of its own; this can be added later as an alias scheme or a second code column.
- **NSS state codes**: used inside NSO surveys, but not in any file we hold.
- **Names as codes**: names differ between files ("Tamilnadu" vs "Tamil Nadu"), so they're not stable.
- **Levels from general knowledge**: rule 4 forbids it.

## Consequences
- Good: every code, level and parent traces to a file or a recorded user confirmation.
- Bad / accepted cost:
  - The codes are PLFS-specific. Dataset B will need its names mapped to these rows via aliases.
  - The levels depend on a file from NFHS, whose reuse licence is unresolved (ADR 0011). Only the State/UT classification is used, no NFHS values.
  - If a State/UT's status changes (as Jammu & Kashmir and Ladakh did in 2019), the level must be updated from a new source.
- Revisit if: an official code list (e.g. LGD) is added to `data/raw/`, or dataset B is chosen.

## Evidence
None yet. Facts: `docs/datasets/plfs.md`, `docs/datasets/nfhs.md`, `data/raw/manifest.json`.

## In an interview
I didn't make up any geography codes or classifications. The codes are the API's own, saved with a hash, and the State/UT split comes from an official publication. The one gap, Manipur, I asked about and recorded rather than filling it in from memory.
