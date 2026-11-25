"""Tolerance (ADR 0014): when does a claimed number match a published one? Decimals only.

- Exact claims: half a unit of the claim's own last stated decimal ("7" covers ±0.5, "7.3"
  covers ±0.05), capped at `exact_cap` percentage points.
- Hedged claims (`approximate: true`, e.g. "about 7%"): min(`approx_band` pp,
  `approx_rel` × the published value), but never narrower than the exact band.
- The hedge band only widens SUPPORTED against the framing row. Misleading rules always use
  the exact band, so a vague number can't be pinned on another slice by chance.
The defaults come from the chance-match reruns recorded in ADR 0014.
"""

from dataclasses import dataclass
from decimal import Decimal

HALF = Decimal("0.5")


@dataclass(frozen=True)
class ToleranceConfig:
    # Defaults chosen in ADR 0014 from the chance-match reruns (docs/datasets/plfs-chance-match*):
    # the largest exact cap keeping every enabled misleading rule at or under 20% is 0.3; the
    # hedge band min(0.5 pp, 5%) gives the lowest measured false-SUPPORTED rate (10.6%).
    exact_cap: Decimal = Decimal("0.3")
    approx_band: Decimal = Decimal("0.5")
    approx_rel: Decimal = Decimal("0.05")


def exact_band(claimed: Decimal, config: ToleranceConfig) -> Decimal:
    """Half a unit of the claim's last stated decimal place, at most `exact_cap`."""
    exponent = claimed.as_tuple().exponent
    if not isinstance(exponent, int):  # NaN or infinity: no precision to speak of
        return Decimal(0)
    half_unit = HALF if exponent >= 0 else HALF.scaleb(exponent)
    return min(half_unit, config.exact_cap)


def hedge_band(claimed: Decimal, published: Decimal, config: ToleranceConfig) -> Decimal:
    """The band for a hedged claim against one published value."""
    relative = min(config.approx_band, config.approx_rel * abs(published))
    return max(exact_band(claimed, config), relative)


def matches(claimed: Decimal, published: Decimal, band: Decimal) -> bool:
    """Inclusive: |claimed − published| ≤ band."""
    return abs(claimed - published) <= band
