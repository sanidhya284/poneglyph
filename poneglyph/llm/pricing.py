"""Per-token prices for the models in ADR 0013.

Source: https://platform.claude.com/docs/en/about-claude/pricing (read 2026-11-23), base
input and output prices, USD per million tokens. A model not listed here has no price and
`cost_usd` raises: a price is never guessed. Local Ollama models cost nothing.
"""

from dataclasses import dataclass
from decimal import Decimal

MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Price:
    input_per_mtok: Decimal
    output_per_mtok: Decimal


# Claude Haiku 5.5 is priced by prompt length: prompts over 100,000 input tokens pay more.
HAIKU_LONG_PROMPT_TOKENS = 100_000

ANTHROPIC_PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(Decimal("0.10"), Decimal("0.50")),
    "claude-sonnet-5-5": Price(Decimal("2"), Decimal("10")),
}
ANTHROPIC_LONG_PROMPT_PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(Decimal("0.50"), Decimal("2.50")),
}


class UnknownPriceError(Exception):
    """The model has no entry in the price table."""


def price_for(provider: str, model: str, tokens_in: int) -> Price:
    if provider == "ollama":
        return Price(Decimal(0), Decimal(0))
    if provider != "anthropic" or model not in ANTHROPIC_PRICES:
        raise UnknownPriceError(f"no price recorded for {provider} model {model!r}")
    if tokens_in > HAIKU_LONG_PROMPT_TOKENS and model in ANTHROPIC_LONG_PROMPT_PRICES:
        return ANTHROPIC_LONG_PROMPT_PRICES[model]
    return ANTHROPIC_PRICES[model]


def cost_usd(provider: str, model: str, tokens_in: int, tokens_out: int) -> Decimal:
    """Cost of one call. Output tokens include thinking tokens (they're billed as output)."""
    price = price_for(provider, model, tokens_in)
    return (tokens_in * price.input_per_mtok + tokens_out * price.output_per_mtok) / MILLION
