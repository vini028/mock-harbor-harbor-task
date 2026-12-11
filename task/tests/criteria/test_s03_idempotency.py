"""Scenario 3: idempotent retry does not duplicate money or journal entries."""

from __future__ import annotations

from decimal import Decimal

from helpers import (
    assert_journal_balanced,
    issue_invoice,
    journal_entry_count,
    make_service,
    net,
)


def test_s03_retry_with_same_key_is_a_no_op():
    """Replaying the same settlement returns the original payment exactly once."""

    service = make_service()
    invoice = issue_invoice(service, unit_price="100.00")

    first = service.settle_payment(
        customer_id="acme",
        amount="110.00",
        idempotency_key="s03-key",
    )
    entries_after_first = journal_entry_count(service)

    second = service.settle_payment(
        customer_id="acme",
        amount="110.00",
        idempotency_key="s03-key",
    )

    assert second.duplicate is True
    assert second.payment.id == first.payment.id
    assert second.payment.applied_amount == first.payment.applied_amount
    assert invoice.amount_paid == Decimal("110.00")
    assert invoice.status == "paid"
    assert len(service.list_payments()) == 1
    assert journal_entry_count(service) == entries_after_first
    assert net(service, "bank") == Decimal("110.00")
    assert_journal_balanced(service)
