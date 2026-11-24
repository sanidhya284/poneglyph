"""Load geographies (India + every State/UT in the PLFS API files) and their aliases (P07).

Sources, so nothing here is invented (ADR 0019):
  - Codes: the PLFS API's own `state_code` values, from the API filter list
    (data/raw/plfs/plfs_api_filters_lfpr_annual_calendar.json; 99 = All India). Stored as
    "plfs_api_state_code:<n>".
  - Levels: the NFHS-6 India and State/UT Fact Sheets table of contents (PDF page 21), which
    lists "STATE FACT SHEETS" and "UNION TERRITORY FACT SHEETS". Manipur is not in NFHS-6;
    its level ("state") was confirmed by the user on 2026-11-22.
  - Parent: every State/UT's parent is India; India has none.
  - Aliases: only spellings that occur in the PLFS API files and the PLFS report PDF
    (State/UT table spellings, and the plain "India" of the Highlights, PDF page 19).
Loading is idempotent: existing rows are kept; a conflicting existing row is an error.
"""

import json
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.db.models import Geography, GeographyAlias
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.match.normalise import normalise_name

CODE_PREFIX = "plfs_api_state_code:"
NATIONAL_STATE_CODE = 99

# Level of each State/UT, keyed by the PLFS API spelling.
# From the NFHS-6 fact sheets table of contents (data/raw/nfhs/nfhs6_factsheets_india_states.pdf,
# PDF page 21). NFHS spells two of them differently: "NCT of Delhi" (API "Delhi") and
# "Dadra & Nagar Haveli and Daman & Diu" (API "Dadra & Nagar Haveli & Daman & Diu").
UNION_TERRITORIES = frozenset(
    {
        "Andaman & Nicobar Islands",
        "Chandigarh",
        "Dadra & Nagar Haveli & Daman & Diu",
        "Jammu & Kashmir",
        "Ladakh",
        "Lakshadweep",
        "Delhi",
        "Puducherry",
    }
)
STATES = frozenset(
    {
        "Andhra Pradesh",
        "Arunachal Pradesh",
        "Assam",
        "Bihar",
        "Chhattisgarh",
        "Goa",
        "Gujarat",
        "Haryana",
        "Himachal Pradesh",
        "Jharkhand",
        "Karnataka",
        "Kerala",
        "Madhya Pradesh",
        "Maharashtra",
        "Meghalaya",
        "Mizoram",
        "Nagaland",
        "Odisha",
        "Punjab",
        "Rajasthan",
        "Sikkim",
        "Tamil Nadu",
        "Telangana",
        "Tripura",
        "Uttar Pradesh",
        "Uttarakhand",
        "West Bengal",
        # Not in NFHS-6. Level confirmed by the user on 2026-11-22 (devlog, P06+P07).
        "Manipur",
    }
)

# Spellings in the PLFS report PDF (Appendix A State/UT tables) that differ from the API name.
# Found by scanning the first column of the State/UT tables (devlog, P06+P07).
PDF_SPELLINGS = {
    "Andaman & N. Island": "Andaman & Nicobar Islands",
    "all India": "All India",
    "all-India": "All India",
    "Tamilnadu": "Tamil Nadu",
    "D & N. Haveli & Daman & Diu": "Dadra & Nagar Haveli & Daman & Diu",
    "Puduchery": "Puducherry",
    "Jammu&Kashmir": "Jammu & Kashmir",
}


# Plain national forms the report uses for the nation outside the State/UT tables. "India"
# appears as a place in the Highlights, PDF page 19 (e.g. "persons of age 15-29 years in
# India"). "INDIA" normalises to the same alias. "Bharat" does not occur in the report.
NATIONAL_SPELLINGS = {
    "India": "All India",
}


class GeographyLoadError(Exception):
    """Geographies can't be loaded without guessing (missing level, conflicting row, ...)."""


@dataclass
class LoadResult:
    geographies_created: int = 0
    geographies_existing: int = 0
    aliases_created: int = 0
    aliases_existing: int = 0


@dataclass(frozen=True)
class StateCode:
    code: int
    name: str


def read_state_codes(files: PlfsApiFiles) -> list[StateCode]:
    """The PLFS API's state_code list (code, name as the API spells it)."""
    data = json.loads(files.codes.read_text(encoding="utf-8"))
    return [
        StateCode(int(entry["state_code"]), entry["description"]) for entry in data["data"]["state"]
    ]


def plfs_api_geography_names(files: PlfsApiFiles) -> set[str]:
    """Every distinct `state` value in the PLFS API data files."""
    names: set[str] = set()
    for path in files.indicators.values():
        records = json.loads(path.read_text(encoding="utf-8"))["data"]
        names.update(record["state"] for record in records)
    return names


def level_for(state: StateCode) -> str:
    if state.code == NATIONAL_STATE_CODE:
        return "national"
    if state.name in UNION_TERRITORIES:
        return "ut"
    if state.name in STATES:
        return "state"
    raise GeographyLoadError(f"no recorded level for {state.name!r} (code {state.code})")


def get_or_create_geography(
    session: Session, state: StateCode, parent_id: int | None, result: LoadResult
) -> Geography:
    code = f"{CODE_PREFIX}{state.code}"
    level = level_for(state)
    existing = session.scalar(select(Geography).where(Geography.code == code))
    if existing is not None:
        if (existing.name, existing.level, existing.parent_id) != (state.name, level, parent_id):
            raise GeographyLoadError(f"existing geography {code} differs from the source")
        result.geographies_existing += 1
        return existing
    geography = Geography(code=code, name=state.name, level=level, parent_id=parent_id)
    session.add(geography)
    session.flush()
    result.geographies_created += 1
    return geography


def add_alias(session: Session, spelling: str, geography: Geography, result: LoadResult) -> None:
    alias = normalise_name(spelling)
    existing = session.scalar(select(GeographyAlias).where(GeographyAlias.alias == alias))
    if existing is not None:
        if existing.geography_id != geography.id:
            raise GeographyLoadError(f"alias {alias!r} already points to another geography")
        result.aliases_existing += 1
        return
    session.add(GeographyAlias(alias=alias, geography_id=geography.id))
    session.flush()
    result.aliases_created += 1


def load_geographies(session: Session, files: PlfsApiFiles) -> LoadResult:
    """Create the national row, every State/UT, and their aliases. Safe to run again."""
    states = read_state_codes(files)
    by_name = {s.name: s for s in states}
    missing = plfs_api_geography_names(files) - by_name.keys()
    if missing:
        raise GeographyLoadError(f"names in the PLFS data have no state_code: {sorted(missing)}")

    national = [s for s in states if s.code == NATIONAL_STATE_CODE]
    if len(national) != 1:
        raise GeographyLoadError("expected exactly one All India entry (state_code 99)")

    result = LoadResult()
    india = get_or_create_geography(session, national[0], None, result)
    rows = {national[0].name: india}
    for state in sorted(states, key=lambda s: s.code):
        if state.code != NATIONAL_STATE_CODE:
            rows[state.name] = get_or_create_geography(session, state, india.id, result)

    # Several spellings can normalise to the same alias ("all India", "all-India"); each
    # alias is stored once, and must not point to two different geographies.
    spellings = {s.name: s.name for s in states} | PDF_SPELLINGS | NATIONAL_SPELLINGS
    target_by_alias: dict[str, str] = {}
    for spelling, api_name in spellings.items():
        alias = normalise_name(spelling)
        if target_by_alias.setdefault(alias, api_name) != api_name:
            raise GeographyLoadError(f"spelling {spelling!r} normalises to a different place")
    for alias, api_name in target_by_alias.items():
        add_alias(session, alias, rows[api_name], result)
    return result
