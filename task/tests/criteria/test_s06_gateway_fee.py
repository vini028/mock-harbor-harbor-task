"""Scenario 6: gateway fee is settled as gross = net + fee."""

from __future__ import annotations

from decimal import Decimal

from helpers import (
    assert_journal_balanced,
    issue_invoice,
    make_service,
    net,
)


def test_s06_gateway_fee_settles_the_full_invoice_balance():
    """A surcharged payment applies the net amount and records the fee separately."""

    service = make_service()
    invoice = issue_invoice(service, unit_price="100.00")
    assert invoice.total == Decimal("110.00")

    result = service.settle_payment(
        customer_id="acme",
        amount="110.00",
        fee="3.30",
        gross="113.30",
        idempotency_key="s06-fee",
    )

    assert result.payment.net_amount == Decimal("110.00")
    assert result.payment.fee_amount == Decimal("3.30")
    assert result.payment.gross_amount == Decimal("113.30")
    assert (
        result.payment.net_amount + result.payment.fee_amount
        == result.payment.gross_amount
    )
    assert result.payment.applied_amount == Decimal("110.00")
    assert invoice.status == "paid"
    assert invoice.open_balance == Decimal("0.00")
    assert net(service, "accounts_receivable") == Decimal("0.00")
    assert net(service, "bank") == Decimal("113.30")
    assert net(service, "gateway_fee_income") == Decimal("-3.30")
    assert_journal_balanced(service)
