"""Tolerance (ADR 0014, split by ADR 0029): a SUPPORTED band and a misleading-rules band, both
half a unit of the claim's precision with their own caps, plus the hedge band."""

from decimal import Decimal

import pytest

from poneglyph.verdict.tolerance import (
    ToleranceConfig,
    hedge_band,
    matches,
    misleading_band,
    supported_band,
)

# Mechanism tests use explicit settings; the defaults are pinned in their own test below.
MECHANISM = ToleranceConfig(
    supported_cap=Decimal("0.5"),
    misleading_cap=Decimal("0.5"),
    approx_band=Decimal("1.0"),
    approx_rel=Decimal("0.10"),
)


@pytest.mark.parametrize(
    ("claimed", "band"),
    [
        ("7", "0.5"),  # integer: half a unit
        ("7.3", "0.05"),  # one decimal
        ("7.25", "0.005"),  # two decimals
        ("7.0", "0.05"),  # a stated ".0" is one decimal of precision
        ("70", "0.5"),
    ],
)
def test_band_is_half_a_unit_of_the_claims_precision(claimed: str, band: str) -> None:
    assert supported_band(Decimal(claimed), MECHANISM) == Decimal(band)
    assert misleading_band(Decimal(claimed), MECHANISM) == Decimal(band)


def test_each_band_has_its_own_cap() -> None:
    split = ToleranceConfig(supported_cap=Decimal("0.5"), misleading_cap=Decimal("0.3"))
    assert supported_band(Decimal("7"), split) == Decimal("0.5")
    assert misleading_band(Decimal("7"), split) == Decimal("0.3")
    # One-decimal claims are under both caps.
    assert supported_band(Decimal("7.1"), split) == misleading_band(Decimal("7.1"), split)
    # Scientific-notation Decimals (e.g. 7E+1) are integers too.
    assert misleading_band(Decimal("7E+1"), split) == Decimal("0.3")


@pytest.mark.parametrize(
    ("published", "claimed", "band"),
    [
        ("10.0", "11", "1.0"),  # min(1.0, 10% of 10.0 = 1.0)
        ("5.5", "6.2", "0.55"),  # 10% of 5.5 is smaller than 1.0
        ("40.0", "41.5", "1.0"),  # capped at 1.0 pp
        ("1.2", "1", "0.5"),  # never narrower than the SUPPORTED band (0.5 for an integer)
    ],
)
def test_hedge_band(published: str, claimed: str, band: str) -> None:
    assert hedge_band(Decimal(claimed), Decimal(published), MECHANISM) == Decimal(band)


@pytest.mark.parametrize(
    ("claimed", "published", "band", "result"),
    [
        ("5", "5.5", "0.5", True),  # inclusive edge
        ("6", "5.5", "0.5", True),
        ("4.9", "5.5", "0.5", False),
        ("7.3", "7.35", "0.05", True),
        ("7.3", "7.36", "0.05", False),
    ],
)
def test_matches_is_inclusive_and_exact_in_decimals(
    claimed: str, published: str, band: str, result: bool
) -> None:
    assert matches(Decimal(claimed), Decimal(published), Decimal(band)) is result


def test_defaults_are_the_adr_choices() -> None:
    """ADR 0029: SUPPORTED cap 0.5 (ordinary rounding), misleading cap 0.3 (the M4
    measurement in ADR 0014); hedge min(0.5 pp, 5%) (ADR 0014)."""
    default = ToleranceConfig()
    assert default == ToleranceConfig(
        supported_cap=Decimal("0.5"),
        misleading_cap=Decimal("0.3"),
        approx_band=Decimal("0.5"),
        approx_rel=Decimal("0.05"),
    )
    assert supported_band(Decimal("7"), default) == Decimal("0.5")
    assert misleading_band(Decimal("7"), default) == Decimal("0.3")
    assert hedge_band(Decimal("7.0"), Decimal("7.0"), default) == Decimal("0.35")


def test_settings_defaults_match_the_engine_defaults() -> None:
    from poneglyph.config import Settings, tolerance_config

    settings = Settings(database_url="postgresql+psycopg://x@127.0.0.1:1/x")
    assert tolerance_config(settings) == ToleranceConfig()
