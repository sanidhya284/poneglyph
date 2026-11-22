"""Where each PLFS API slice is printed in the report (table + page), for the second locator.

Mirrors docs/datasets/plfs.md "Citation map". Every page in it was checked by reading the page
headings of data/raw/plfs/plfs_2025_annual_report_rev.pdf (2026-11-22). Each table has one page
per value of the dimension that varies by page, in the order listed here.
"""

from dataclasses import dataclass

from poneglyph.dimensions import ActivityMeasure, AgeGroup, BreakdownType, Indicator, Sector, Sex

# Appendix A pages are printed as "A-<n>" where n = PDF page - 77 (e.g. PDF 142 = "A-65",
# PDF 275 = "A-198", PDF 359 = "A-282"; docs/datasets/plfs.md).
APPENDIX_OFFSET = 77


@dataclass(frozen=True)
class ReportLocation:
    table: str  # as the report names it, e.g. "Table (18.0)"
    pdf_page: int
    printed_page: str


# Usual status (ps+ss) by State/UT, one page per age group in this order.
PS_SS_TABLES = {
    Indicator.LFPR: ("16.0", 142),
    Indicator.WPR: ("17.0", 147),
    Indicator.UR: ("18.0", 152),
}
PS_SS_AGE_ORDER = (AgeGroup.AGE_15_29, AgeGroup.AGE_15_59, AgeGroup.AGE_15_PLUS, AgeGroup.ALL_AGES)

# Current weekly status by State/UT, one page per age group in this order.
CWS_TABLES = {Indicator.LFPR: ("30", 275), Indicator.WPR: ("31", 277), Indicator.UR: ("32", 279)}
CWS_AGE_ORDER = (AgeGroup.AGE_15_PLUS, AgeGroup.ALL_AGES)

# ps+ss, age 15+, by education level and State/UT, one page per sector x sex in this order.
EDUCATION_TABLES = {
    Indicator.LFPR: ("22", 202),
    Indicator.WPR: ("23", 211),
    Indicator.UR: ("24", 220),
}
EDUCATION_SECTOR_ORDER = (Sector.RURAL, Sector.URBAN, Sector.RURAL_URBAN)
EDUCATION_SEX_ORDER = (Sex.MALE, Sex.FEMALE, Sex.PERSON)

# LFPR, WPR and UR together, all-India, one page per group in this order (API labels).
SOCIAL_GROUP_TABLE = ("48", 359)
SOCIAL_GROUP_ORDER = ("scheduled tribe", "scheduled caste", "other backward class", "others", "all")
RELIGION_TABLE = ("50", 365)
RELIGION_ORDER = ("Hinduism", "Islam", "Christianity", "Sikhism", "all")


def _location(table: str, pdf_page: int) -> ReportLocation:
    return ReportLocation(f"Table ({table})", pdf_page, f"A-{pdf_page - APPENDIX_OFFSET}")


def report_location(
    indicator: Indicator,
    measure: ActivityMeasure,
    age_group: AgeGroup,
    sex: Sex,
    sector: Sector,
    breakdown_type: BreakdownType | None,
    breakdown_value: str | None,
) -> ReportLocation | None:
    """The report table and page for one slice, or None if the map has no entry for it."""
    if breakdown_type is None:
        if measure is ActivityMeasure.PS_SS and age_group in PS_SS_AGE_ORDER:
            table, first = PS_SS_TABLES[indicator]
            return _location(table, first + PS_SS_AGE_ORDER.index(age_group))
        if measure is ActivityMeasure.CWS and age_group in CWS_AGE_ORDER:
            table, first = CWS_TABLES[indicator]
            return _location(table, first + CWS_AGE_ORDER.index(age_group))
        return None
    if measure is not ActivityMeasure.PS_SS:
        return None
    if breakdown_type is BreakdownType.EDUCATION:
        table, first = EDUCATION_TABLES[indicator]
        offset = EDUCATION_SECTOR_ORDER.index(sector) * 3 + EDUCATION_SEX_ORDER.index(sex)
        return _location(table, first + offset)
    if breakdown_type is BreakdownType.SOCIAL_GROUP and breakdown_value in SOCIAL_GROUP_ORDER:
        table, first = SOCIAL_GROUP_TABLE
        return _location(table, first + SOCIAL_GROUP_ORDER.index(breakdown_value))
    if breakdown_type is BreakdownType.RELIGION and breakdown_value in RELIGION_ORDER:
        table, first = RELIGION_TABLE
        return _location(table, first + RELIGION_ORDER.index(breakdown_value))
    return None
