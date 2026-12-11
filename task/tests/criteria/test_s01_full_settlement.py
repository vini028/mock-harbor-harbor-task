"""Scenario 1: full single-currency settlement with balanced double entry."""

from __future__ import annotations

from decimal import Decimal

from helpers import (
    assert_journal_balanced,
    make_api,
    net,
)


def test_s01_full_settlement_posts_balanced_double_entry():
    """Paying an invoice in full clears receivables and balances every entry."""

    api = make_api()
    invoice = api.create_invoice(
        customer_id="acme",
        lines=[
            {"description": "Consulting", "quantity": "1", "unit_price": "100.00"},
            {"description": "Support", "quantity": "1", "unit_price": "50.00"},
        ],
    )

    assert invoice.subtotal == Decimal("150.00")
    assert invoice.tax == Decimal("15.00")
    assert invoice.total == Decimal("165.00")

    result = api.collect_payment(
        customer_id="acme",
        amount="165.00",
        idempotency_key="s01-full",
    )

    assert result.duplicate is False
    assert result.payment.applied_amount == Decimal("165.00")
    assert result.payment.allocations[0].invoice_id == invoice.id
    assert invoice.status == "paid"
    assert invoice.open_balance == Decimal("0.00")
    assert net(api.service, "accounts_receivable") == Decimal("0.00")
    assert net(api.service, "revenue") == Decimal("-150.00")
    assert net(api.service, "gst_payable") == Decimal("-15.00")
    assert net(api.service, "bank") == Decimal("165.00")
    assert_journal_balanced(api.service)
