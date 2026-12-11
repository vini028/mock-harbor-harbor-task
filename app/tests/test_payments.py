"""Payment settlement tests."""

from datetime import date
from decimal import Decimal

import pytest

from gst_ledger import (
    IdempotencyConflict,
    InvalidAmount,
    InvoiceLine,
    InvoicingService,
    ValidationError,
)


def test_partial_payments_reach_exact_balance(service: InvoicingService):
    invoice = service.issue_invoice(
        customer_id="acme",
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("1000.00"))],
    )

    first = service.settle_payment(
        customer_id="acme",
        amount="333.33",
        idempotency_key="pay-1",
    )
    assert first.applied_amount == Decimal("333.33")
    assert invoice.status == "partially_paid"
    assert invoice.open_balance == Decimal("766.67")

    service.settle_payment(customer_id="acme", amount="333.33", idempotency_key="pay-2")
    assert invoice.status == "partially_paid"

    service.settle_payment(customer_id="acme", amount="433.34", idempotency_key="pay-3")
    assert invoice.status == "paid"
    assert invoice.open_balance == Decimal("0.00")
    assert invoice.amount_paid == Decimal("1100.00")


def test_idempotent_retry_returns_the_original_payment(service: InvoicingService):
    invoice = service.issue_invoice(
        customer_id="acme",
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("100.00"))],
    )
    first = service.settle_payment(
        customer_id="acme",
        amount="110.00",
        idempotency_key="same-key",
    )
    entries_after_first = len(service.ledger.entries)

    second = service.settle_payment(
        customer_id="acme",
        amount="110.00",
        idempotency_key="same-key",
    )

    assert second.duplicate is True
    assert second.payment.id == first.payment.id
    assert invoice.amount_paid == Decimal("110.00")
    assert len(service.list_payments()) == 1
    assert len(service.ledger.entries) == entries_after_first


def test_idempotency_key_conflict_is_rejected(service: InvoicingService):
    service.issue_invoice(
        customer_id="acme",
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("100.00"))],
    )
    service.settle_payment(customer_id="acme", amount="50.00", idempotency_key="key")

    with pytest.raises(IdempotencyConflict):
        service.settle_payment(customer_id="acme", amount="60.00", idempotency_key="key")


def test_gateway_fee_is_part_of_gross(service: InvoicingService):
    invoice = service.issue_invoice(
        customer_id="acme",
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("100.00"))],
    )
    result = service.settle_payment(
        customer_id="acme",
        amount="110.00",
        fee="3.30",
        gross="113.30",
        idempotency_key="fee-1",
    )

    assert result.payment.net_amount == Decimal("110.00")
    assert result.payment.fee_amount == Decimal("3.30")
    assert result.payment.gross_amount == Decimal("113.30")
    assert invoice.status == "paid"
    assert service.ledger.balance("bank") == Decimal("113.30")
    assert service.ledger.balance("gateway_fee_income") == Decimal("-3.30")


def test_gateway_fee_must_match_gross(service: InvoicingService):
    service.issue_invoice(
        customer_id="acme",
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("100.00"))],
    )
    with pytest.raises(ValidationError):
        service.settle_payment(
            customer_id="acme",
            amount="110.00",
            fee="3.30",
            gross="110.00",
            idempotency_key="bad-gross",
        )


def test_payment_allocates_oldest_due_date_first(service: InvoicingService):
    older = service.issue_invoice(
        customer_id="acme",
        issue_date=date(2026, 1, 1),
        due_date=date(2026, 1, 10),
        lines=[InvoiceLine("Older", Decimal("1"), Decimal("100.00"))],
    )
    newer = service.issue_invoice(
        customer_id="acme",
        issue_date=date(2026, 1, 1),
        due_date=date(2026, 2, 10),
        lines=[InvoiceLine("Newer", Decimal("1"), Decimal("200.00"))],
    )

    result = service.settle_payment(
        customer_id="acme",
        amount="260.00",
        idempotency_key="allocate-1",
    )

    assert [item.invoice_id for item in result.payment.allocations] == [older.id, newer.id]
    assert older.status == "paid"
    assert newer.status == "partially_paid"
    assert newer.open_balance == Decimal("70.00")


def test_payment_rejects_invalid_amounts(service: InvoicingService):
    service.issue_invoice(
        customer_id="acme",
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("100.00"))],
    )
    with pytest.raises(InvalidAmount):
        service.settle_payment(customer_id="acme", amount="0", idempotency_key="zero")
