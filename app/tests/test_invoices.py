"""Invoice and ledger tests."""

from decimal import Decimal

import pytest

from gst_ledger import InvoiceLine, InvoicingService, UnbalancedEntry, ValidationError
from gst_ledger.ledger import Ledger
from gst_ledger.models import JournalLine


def test_invoice_totals_and_status(service: InvoicingService):
    invoice = service.issue_invoice(
        customer_id="acme",
        lines=[
            InvoiceLine("Widgets", Decimal("3"), Decimal("10.00")),
            InvoiceLine("Setup", Decimal("1"), Decimal("50.00")),
        ],
    )

    assert invoice.subtotal == Decimal("80.00")
    assert invoice.tax == Decimal("8.00")
    assert invoice.total == Decimal("88.00")
    assert invoice.status == "issued"
    assert invoice.open_balance == Decimal("88.00")


def test_issue_invoice_posts_balanced_double_entry(service: InvoicingService):
    invoice = service.issue_invoice(
        customer_id="acme",
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("200.00"))],
    )

    entry = service.ledger.entries[-1]
    assert entry.reference == invoice.id
    assert entry.is_balanced
    assert service.ledger.balance("accounts_receivable") == Decimal("220.00")
    assert service.ledger.balance("revenue") == Decimal("-200.00")
    assert service.ledger.balance("gst_payable") == Decimal("-20.00")
    assert service.ledger.is_balanced()


def test_ledger_rejects_unbalanced_entries():
    ledger = Ledger()
    with pytest.raises(UnbalancedEntry):
        ledger.post(
            reference="bad",
            memo="bad",
            lines=[
                JournalLine("bank", debit=Decimal("10.00")),
                JournalLine("revenue", credit=Decimal("9.00")),
            ],
        )


def test_invoice_validation(service: InvoicingService):
    with pytest.raises(ValidationError):
        service.issue_invoice(customer_id="acme", lines=[])
    with pytest.raises(ValidationError):
        service.issue_invoice(
            customer_id="acme",
            lines=[InvoiceLine("Bad", Decimal("0"), Decimal("10.00"))],
        )
