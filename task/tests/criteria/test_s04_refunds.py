"""Scenario 4: partial and full refunds reverse status and accounting."""

from __future__ import annotations

from decimal import Decimal

from helpers import (
    assert_journal_balanced,
    issue_invoice,
    make_service,
    net,
)


def test_s04_partial_then_full_refund_offsets_the_original_sale():
    """Refunds reverse revenue and GST, and a full refund marks the invoice refunded."""

    service = make_service()
    invoice = issue_invoice(service, unit_price="200.00")
    assert invoice.total == Decimal("220.00")
    service.settle_payment(
        customer_id="acme", amount="220.00", idempotency_key="s04-pay"
    )

    partial = service.refund_invoice(
        invoice_id=invoice.id,
        amount="55.00",
        reason="partial return",
    )

    assert partial.amount == Decimal("55.00")
    assert invoice.status == "paid"
    assert invoice.refunded_amount == Decimal("55.00")
    assert net(service, "revenue") == Decimal("-150.00")
    assert net(service, "gst_payable") == Decimal("-15.00")
    assert net(service, "bank") == Decimal("165.00")

    full = service.refund_invoice(
        invoice_id=invoice.id,
        amount="165.00",
        reason="full return",
    )

    assert full.amount == Decimal("165.00")
    assert invoice.status == "refunded"
    assert invoice.refunded_amount == Decimal("220.00")
    assert net(service, "revenue") == Decimal("0.00")
    assert net(service, "gst_payable") == Decimal("0.00")
    assert net(service, "bank") == Decimal("0.00")
    assert len(service.list_refunds(invoice_id=invoice.id)) == 2
    assert_journal_balanced(service)
