"""Refund tests."""

from decimal import Decimal

import pytest

from gst_ledger import InsufficientRefundable, InvoiceLine, InvoicingService


def _paid_invoice(service: InvoicingService):
    invoice = service.issue_invoice(
        customer_id="acme",
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("200.00"))],
    )
    service.settle_payment(
        customer_id="acme",
        amount="220.00",
        idempotency_key="refund-source",
    )
    return invoice


def test_partial_refund_reverses_revenue_and_gst(service: InvoicingService):
    invoice = _paid_invoice(service)

    refund = service.refund_invoice(
        invoice_id=invoice.id,
        amount="55.00",
        reason="goodwill",
    )

    assert refund.amount == Decimal("55.00")
    assert invoice.status == "paid"
    assert invoice.refunded_amount == Decimal("55.00")
    assert service.ledger.balance("revenue") == Decimal("-150.00")
    assert service.ledger.balance("gst_payable") == Decimal("-15.00")
    assert service.ledger.balance("bank") == Decimal("165.00")
    assert service.ledger.entries[-1].is_balanced


def test_full_refund_marks_invoice_refunded(service: InvoicingService):
    invoice = _paid_invoice(service)

    service.refund_invoice(invoice_id=invoice.id, amount="55.00")
    service.refund_invoice(invoice_id=invoice.id, amount="165.00")

    assert invoice.status == "refunded"
    assert invoice.refunded_amount == Decimal("220.00")
    assert service.ledger.balance("revenue") == Decimal("0.00")
    assert service.ledger.balance("gst_payable") == Decimal("0.00")
    assert service.ledger.balance("bank") == Decimal("0.00")


def test_refund_cannot_exceed_paid_amount(service: InvoicingService):
    invoice = _paid_invoice(service)
    with pytest.raises(InsufficientRefundable):
        service.refund_invoice(invoice_id=invoice.id, amount="220.01")
