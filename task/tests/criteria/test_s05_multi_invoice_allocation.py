"""Scenario 5: one payment spreads across invoices oldest due date first."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from helpers import (
    assert_journal_balanced,
    issue_invoice,
    make_service,
    net,
)


def test_s05_single_payment_allocates_oldest_due_date_first():
    """A single payment fills the oldest invoice before touching later ones."""

    service = make_service()
    oldest = issue_invoice(
        service,
        unit_price="100.00",
        due_date=date(2026, 1, 10),
        description="January",
    )
    middle = issue_invoice(
        service,
        unit_price="200.00",
        due_date=date(2026, 2, 10),
        description="February",
    )
    newest = issue_invoice(
        service,
        unit_price="300.00",
        due_date=date(2026, 3, 10),
        description="March",
    )

    result = service.settle_payment(
        customer_id="acme",
        amount="200.00",
        idempotency_key="s05-allocate",
    )

    allocation_ids = [item.invoice_id for item in result.payment.allocations]
    assert allocation_ids == [oldest.id, middle.id]
    assert oldest.status == "paid"
    assert middle.status == "partially_paid"
    assert newest.status == "issued"
    assert oldest.open_balance == Decimal("0.00")
    assert middle.open_balance == Decimal("130.00")
    assert newest.open_balance == Decimal("330.00")
    assert net(service, "accounts_receivable") == Decimal("460.00")
    assert_journal_balanced(service)
