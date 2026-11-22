"""Shared vocabulary for statistical dimensions (docs/datasets/plfs.md).

Used by the series columns (ADR 0020), the ingesters and the eval claim files, so a value
means the same thing everywhere. API labels are mapped to these in poneglyph/ingest/plfs.py.
"""

from enum import StrEnum


class Indicator(StrEnum):
    """PLFS indicators ingested (ADR 0011)."""

    LFPR = "LFPR"
    WPR = "WPR"
    UR = "UR"


class Sex(StrEnum):
    MALE = "male"
    FEMALE = "female"
    PERSON = "person"


class Sector(StrEnum):
    RURAL = "rural"
    URBAN = "urban"
    RURAL_URBAN = "rural_urban"


class ActivityMeasure(StrEnum):
    """ps_ss and cws are in the API; ps (principal status only) is only in the report."""

    PS_SS = "ps_ss"
    CWS = "cws"
    PS = "ps"


class AgeGroup(StrEnum):
    AGE_15_29 = "15-29"
    AGE_15_59 = "15-59"
    AGE_15_PLUS = "15_plus"
    ALL_AGES = "all_ages"


class BreakdownType(StrEnum):
    """Extra breakdowns some PLFS tables have (education, social group, religion)."""

    EDUCATION = "education"
    SOCIAL_GROUP = "social_group"
    RELIGION = "religion"
