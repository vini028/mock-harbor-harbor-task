"""Scenario 2: sequential partial payments reach an exact Decimal balance."""

from __future__ import annotations

from decimal import Decimal

from helpers import assert_journal_balanced, issue_invoice, make_service, net


def test_s02_sequential_partial_payments_reach_exact_balance():
    """Three exact Decimal payments move issued -> partially_paid -> paid."""

    service = make_service()
    invoice = issue_invoice(service, unit_price="300.00")
    assert invoice.total == Decimal("330.00")

    first = service.settle_payment(
        customer_id="acme", amount="100.00", idempotency_key="s02-a"
    )
    assert first.applied_amount == Decimal("100.00")
    assert invoice.status == "partially_paid"
    assert invoice.open_balance == Decimal("230.00")

    second = service.settle_payment(
        customer_id="acme", amount="100.01", idempotency_key="s02-b"
    )
    assert second.applied_amount == Decimal("100.01")
    assert invoice.status == "partially_paid"
    assert invoice.open_balance == Decimal("129.99")

    third = service.settle_payment(
        customer_id="acme", amount="129.99", idempotency_key="s02-c"
    )
    assert third.applied_amount == Decimal("129.99")
    assert invoice.status == "paid"
    assert invoice.amount_paid == Decimal("330.00")
    assert invoice.open_balance == Decimal("0.00")
    assert net(service, "accounts_receivable") == Decimal("0.00")
    assert net(service, "bank") == Decimal("330.00")
    assert_journal_balanced(service)
