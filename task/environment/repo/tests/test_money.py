"""Tests for explicit Decimal rounding."""

from decimal import Decimal

from gst_ledger.money import format_money, money, tax_for, to_decimal


def test_money_uses_half_up_rounding():
    assert money("10.005") == Decimal("10.01")
    assert money(Decimal("10.004")) == Decimal("10.00")


def test_to_decimal_does_not_leak_float_noise():
    assert to_decimal(0.1) == Decimal("0.1")
    assert format_money("12.3") == "12.30"


def test_tax_for_rounds_the_tax_not_the_base():
    assert tax_for("99.99", "0.10") == Decimal("10.00")
    assert tax_for("0.05", "0.10") == Decimal("0.01")
