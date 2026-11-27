"""Rules baseline extractor (P13): regex, keywords and the geography alias lookup. No LLM.

Same interface as the LLM extractor (`Extractor`), so the eval compares them directly. It is
deliberately simple but not deliberately weak: places come from the real `geography_aliases`
table (the same normalisation as the matcher, match/normalise.py), because a baseline that is
weak on purpose would inflate the LLM's advantage.

What it reads (everything else stays null; nothing is defaulted):
- value and unit: the first number followed by %, percent / per cent, (percentage) points,
  lakh or crore; a hedge word right before it (about, nearly, over...) sets `approximate`;
- metric: a known indicator phrase, as written;
- place: the longest alias found as a whole-word phrase, returned in the claim's own spelling;
- period: years like 2025 or 2023-24; with two, the later is the period and the earlier the
  baseline;
- comparison: ratio ("double", "N times") and stated differences ("N points higher") first,
  then change, rank and above/below words; else equals when a value is stated;
- dimensions: sex, sector, activity measure and age group keywords.
It never sets out_of_scope. A missing metric, place or period needs clarification.
"""

import re
import unicodedata
from decimal import Decimal

from poneglyph.config import Settings
from poneglyph.db.session import make_engine, make_sessionmaker
from poneglyph.dimensions import ActivityMeasure, AgeGroup, Sector, Sex
from poneglyph.extract.claim import (
    Claim,
    ClarificationReason,
    Comparison,
    Unit,
    enforce_required_fields,
    unextracted,
)
from poneglyph.llm.provider import Usage
from poneglyph.match.geography import load_place_aliases

DEFAULT_MAX_CHARS: int = Settings.model_fields["max_claim_chars"].default

# "%" isn't a word character, so it can't be followed by \b like the word units.
_NUMBER_UNIT = re.compile(
    r"(?P<number>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>%|per\s?cent\b|percentage\s+points?\b|points?\b|lakh\b|crore\b)",
    re.IGNORECASE,
)
_HEDGE_BEFORE = re.compile(
    r"\b(about|around|nearly|almost|roughly|approximately|close to|over|under)\s*$|~\s*$",
    re.IGNORECASE,
)
_METRICS = re.compile(
    r"\b(unemployment rate|jobless rate|unemployment|"
    r"labour force participation rate|labour force participation|lfpr|"
    r"worker population ratio|wpr)\b",
    re.IGNORECASE,
)
_PERIOD = re.compile(r"\b(20\d\d)(?:\s*[-–]\s*(\d\d))?\b")
_COMPARISONS: tuple[tuple[re.Pattern[str], Comparison], ...] = (
    # Checked first: a ratio or a stated difference is not above/below (ADR 0014).
    (
        re.compile(
            r"\b(double|doubled|twice|half|halved|triple|tripled|\d+(?:\.\d+)? times)\b", re.I
        ),
        Comparison.RATIO,
    ),
    (
        re.compile(
            r"\b\d+(?:\.\d+)?\s*(?:percentage\s+)?points?\s+(higher|lower|more|less)\b", re.I
        ),
        Comparison.DIFFERENCE,
    ),
    (
        re.compile(r"\b(rose|risen|increased|went up|grew|climbed|up from)\b", re.I),
        Comparison.INCREASED,
    ),
    (
        re.compile(r"\b(fell|fallen|decreased|declined|dropped|went down|down from)\b", re.I),
        Comparison.DECREASED,
    ),
    (re.compile(r"\bhighest\b", re.I), Comparison.HIGHEST),
    (re.compile(r"\blowest\b", re.I), Comparison.LOWEST),
    (re.compile(r"\b(more than|above|higher than|exceeds?)\b", re.I), Comparison.ABOVE),
    (re.compile(r"\b(less than|below|lower than)\b", re.I), Comparison.BELOW),
)
_FEMALE = re.compile(r"\b(women|woman|female|females)\b", re.I)
_MALE = re.compile(r"\b(men|man|male|males)\b", re.I)
_RURAL = re.compile(r"\brural\b", re.I)
_URBAN = re.compile(r"\burban\b", re.I)
_CWS = re.compile(r"\b(current weekly status|cws)\b", re.I)
_PS_ONLY = re.compile(r"\busual principal status\b", re.I)
_PS_SS = re.compile(r"\b(usual status|ps\s*\+\s*ss)\b", re.I)
_AGE_15_29 = re.compile(r"\b(15\s*[-–]\s*29|15 to 29|youth|young people)\b", re.I)
_AGE_15_59 = re.compile(r"\b(15\s*[-–]\s*59|15 to 59)\b", re.I)
_AGE_15_PLUS = re.compile(r"(\b15 years and above\b|\b15 and above\b|\b15\+)", re.I)
_AGE_ALL = re.compile(r"\ball ages\b", re.I)
# Words and "&" in the original text, with their positions (for returning the claim's spelling).
_TOKEN = re.compile(r"[^\W_]+|&")


def _unit_of(word: str) -> Unit:
    word = word.casefold()
    if "point" in word:
        return Unit.PERCENTAGE_POINTS
    if word in ("lakh", "crore"):
        return Unit.COUNT
    return Unit.PERCENT  # %, percent, per cent


def _normal_token(token: str) -> str:
    return "and" if token == "&" else unicodedata.normalize("NFKC", token).casefold()


class RulesExtractor:
    """Regex and keyword extraction; places from the geography alias table."""

    def __init__(self, place_aliases: dict[str, str], max_chars: int = DEFAULT_MAX_CHARS) -> None:
        self._alias_tokens = [alias.split() for alias in place_aliases]
        self._max_chars = max_chars
        # No LLM, so nothing is ever used (same interface as the LLM extractor).
        self.last_usage = Usage()

    @property
    def name(self) -> str:
        return "rules"

    def extract(self, text: str) -> Claim:
        if len(text) > self._max_chars:
            return unextracted(ClarificationReason.TOO_LONG)
        value, unit, approximate = self._value(text)
        period, baseline = self._periods(text)
        claim = Claim(
            metric=self._first(_METRICS, text),
            place=self._place(text),
            period=period,
            baseline_period=baseline,
            comparison=self._comparison(text, value),
            value=value,
            unit=unit,
            approximate=approximate,
            sex=self._sex(text),
            sector=self._sector(text),
            activity_measure=self._activity_measure(text),
            age_group=self._age_group(text),
            group=None,  # the rules baseline doesn't read groups (ADR 0041)
            out_of_scope=False,
            needs_clarification=False,
            clarification_reason=None,
        )
        return enforce_required_fields(claim)

    @staticmethod
    def _first(pattern: re.Pattern[str], text: str) -> str | None:
        match = pattern.search(text)
        return match.group(0) if match else None

    @staticmethod
    def _value(text: str) -> tuple[Decimal | None, Unit | None, bool]:
        match = _NUMBER_UNIT.search(text)
        if match is None:
            return None, None, False
        hedged = _HEDGE_BEFORE.search(text[: match.start()]) is not None
        return Decimal(match.group("number")), _unit_of(match.group("unit")), hedged

    def _place(self, text: str) -> str | None:
        tokens = list(_TOKEN.finditer(text))
        normal = [_normal_token(t.group(0)) for t in tokens]
        best: tuple[int, int, int] | None = None  # (length, start index, end index)
        for alias in self._alias_tokens:
            size = len(alias)
            for start in range(len(normal) - size + 1):
                if normal[start : start + size] == alias and (best is None or size > best[0]):
                    best = (size, start, start + size - 1)
        if best is None:
            return None
        return text[tokens[best[1]].start() : tokens[best[2]].end()]

    @staticmethod
    def _periods(text: str) -> tuple[str | None, str | None]:
        found = [m.group(0) for m in _PERIOD.finditer(text)]
        if not found:
            return None, None
        if len(found) == 1:
            return found[0], None
        # Two periods: the later one is the claim's period, the earlier one the baseline.
        ordered = sorted(found[:2], key=lambda p: int(p[:4]))
        return ordered[1], ordered[0]

    @staticmethod
    def _comparison(text: str, value: Decimal | None) -> Comparison | None:
        for pattern, comparison in _COMPARISONS:
            if pattern.search(text):
                return comparison
        return Comparison.EQUALS if value is not None else None

    @staticmethod
    def _sex(text: str) -> Sex | None:
        female, male = bool(_FEMALE.search(text)), bool(_MALE.search(text))
        if female and not male:
            return Sex.FEMALE
        if male and not female:
            return Sex.MALE
        return None

    @staticmethod
    def _sector(text: str) -> Sector | None:
        rural, urban = bool(_RURAL.search(text)), bool(_URBAN.search(text))
        if rural and urban:
            return Sector.RURAL_URBAN
        if rural:
            return Sector.RURAL
        if urban:
            return Sector.URBAN
        return None

    @staticmethod
    def _activity_measure(text: str) -> ActivityMeasure | None:
        if _CWS.search(text):
            return ActivityMeasure.CWS
        if _PS_ONLY.search(text):
            return ActivityMeasure.PS
        if _PS_SS.search(text):
            return ActivityMeasure.PS_SS
        return None

    @staticmethod
    def _age_group(text: str) -> AgeGroup | None:
        for pattern, group in (
            (_AGE_15_29, AgeGroup.AGE_15_29),
            (_AGE_15_59, AgeGroup.AGE_15_59),
            (_AGE_15_PLUS, AgeGroup.AGE_15_PLUS),
            (_AGE_ALL, AgeGroup.ALL_AGES),
        ):
            if pattern.search(text):
                return group
        return None


def build_rules_extractor(settings: Settings) -> RulesExtractor:
    """The rules extractor with place aliases loaded from the database."""
    engine = make_engine(settings)
    try:
        with make_sessionmaker(engine)() as session:
            aliases = load_place_aliases(session)
    finally:
        engine.dispose()
    return RulesExtractor(aliases, settings.max_claim_chars)
