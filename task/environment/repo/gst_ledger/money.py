"""Decimal money helpers.

All monetary arithmetic in this package goes through these helpers so that
rounding is explicit and never depends on binary floating point.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def to_decimal(value: object) -> Decimal:
    """Convert a value to ``Decimal`` without passing through ``float``."""

    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        # ``str`` first: Decimal(0.1) is not the same as Decimal("0.1").
        return Decimal(str(value))
    return Decimal(str(value))


def money(value: object) -> Decimal:
    """Quantise a value to cents using commercial half-up rounding."""

    return to_decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def tax_for(amount: object, rate: object) -> Decimal:
    """Return the tax on ``amount`` at ``rate``, rounded to cents."""

    return money(to_decimal(amount) * to_decimal(rate))


def format_money(value: object) -> str:
    """Render a value as a fixed two-decimal string."""

    return f"{money(value):.2f}"
