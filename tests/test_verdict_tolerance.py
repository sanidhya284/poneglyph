"""Tolerance (ADR 0014): precision-based exact band with a cap, and the hedge band."""

from decimal import Decimal

import pytest

from poneglyph.verdict.tolerance import ToleranceConfig, exact_band, hedge_band, matches

# Mechanism tests use explicit settings (cap 0.5, hedge min(1.0 pp, 10%)); the defaults chosen
# in ADR 0014 are pinned separately below.
DEFAULT = ToleranceConfig(
    exact_cap=Decimal("0.5"), approx_band=Decimal("1.0"), approx_rel=Decimal("0.10")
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
def test_exact_band_is_half_a_unit_of_the_claims_precision(claimed: str, band: str) -> None:
    assert exact_band(Decimal(claimed), DEFAULT) == Decimal(band)


def test_exact_band_is_capped() -> None:
    assert exact_band(Decimal("7"), ToleranceConfig(exact_cap=Decimal("0.3"))) == Decimal("0.3")
    # Scientific-notation Decimals (e.g. 7E+1) are integers too: still capped at 0.5.
    assert exact_band(Decimal("7E+1"), DEFAULT) == Decimal("0.5")


@pytest.mark.parametrize(
    ("published", "claimed", "band"),
    [
        ("10.0", "11", "1.0"),  # min(1.0, 10% of 10.0 = 1.0)
        ("5.5", "6.2", "0.55"),  # 10% of 5.5 is smaller than 1.0
        ("40.0", "41.5", "1.0"),  # capped at 1.0 pp
        ("1.2", "1", "0.5"),  # never narrower than the exact band (0.5 for an integer)
    ],
)
def test_hedge_band(published: str, claimed: str, band: str) -> None:
    assert hedge_band(Decimal(claimed), Decimal(published), DEFAULT) == Decimal(band)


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


def test_defaults_are_the_adr_0014_choice() -> None:
    """Cap 0.3 (largest band keeping every enabled misleading rule at or under 20%); hedge
    min(0.5 pp, 5%) (lowest measured false-SUPPORTED rate). See ADR 0014."""
    assert ToleranceConfig() == ToleranceConfig(
        exact_cap=Decimal("0.3"), approx_band=Decimal("0.5"), approx_rel=Decimal("0.05")
    )
    assert exact_band(Decimal("7"), ToleranceConfig()) == Decimal("0.3")
    assert hedge_band(Decimal("7.0"), Decimal("7.0"), ToleranceConfig()) == Decimal("0.35")


def test_settings_defaults_match_the_engine_defaults() -> None:
    from poneglyph.config import Settings, tolerance_config

    settings = Settings(database_url="postgresql+psycopg://x@127.0.0.1:1/x")
    assert tolerance_config(settings) == ToleranceConfig()
