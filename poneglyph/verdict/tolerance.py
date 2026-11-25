"""Tolerance (ADR 0014, split by ADR 0029): when does a claimed number match a published one?

- SUPPORTED band (exact claims): half a unit of the claim's own last stated decimal ("7" covers
  ±0.5, "7.3" covers ±0.05), capped at `supported_cap` (default 0.5). So "7%" for a published
  6.6 is ordinary rounding and SUPPORTED (ADR 0005: no confident-false verdict over rounding).
- Misleading-rules band: the same half unit, capped at `misleading_cap` (default 0.3). At ±0.4,
  M4 on a defaulted sector fires by chance more than 20% of the time (ADR 0014).
- Hedged claims (`approximate: true`, e.g. "about 7%"): min(`approx_band` pp,
  `approx_rel` × the published value), never narrower than the SUPPORTED band, and for
  SUPPORTED only.
Decimals only, inclusive bounds.
"""

from dataclasses import dataclass
from decimal import Decimal

HALF = Decimal("0.5")


@dataclass(frozen=True)
class ToleranceConfig:
    # Defaults from the chance-match reruns (docs/datasets/plfs-chance-match*): ADR 0029 for the
    # two caps (integer claims' false SUPPORTED at ±0.5: 11.8%), ADR 0014 for the hedge band.
    supported_cap: Decimal = Decimal("0.5")
    misleading_cap: Decimal = Decimal("0.3")
    approx_band: Decimal = Decimal("0.5")
    approx_rel: Decimal = Decimal("0.05")


def _half_unit(claimed: Decimal) -> Decimal:
    """Half a unit of the claim's last stated decimal place."""
    exponent = claimed.as_tuple().exponent
    if not isinstance(exponent, int):  # NaN or infinity: no precision to speak of
        return Decimal(0)
    return HALF if exponent >= 0 else HALF.scaleb(exponent)


def supported_band(claimed: Decimal, config: ToleranceConfig) -> Decimal:
    """The band for SUPPORTED on an exact claim: half a unit, at most `supported_cap`."""
    return min(_half_unit(claimed), config.supported_cap)


def misleading_band(claimed: Decimal, config: ToleranceConfig) -> Decimal:
    """The band for the misleading rules: half a unit, at most `misleading_cap`."""
    return min(_half_unit(claimed), config.misleading_cap)


def hedge_band(claimed: Decimal, published: Decimal, config: ToleranceConfig) -> Decimal:
    """The band for a hedged claim against one published value."""
    relative = min(config.approx_band, config.approx_rel * abs(published))
    return max(supported_band(claimed, config), relative)


def matches(claimed: Decimal, published: Decimal, band: Decimal) -> bool:
    """Inclusive: |claimed − published| ≤ band."""
    return abs(claimed - published) <= band
