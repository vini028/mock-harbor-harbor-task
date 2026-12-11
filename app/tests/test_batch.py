"""Batch reconciliation tests."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from gst_ledger import BatchReconciler, InvoiceLine, InvoicingService


def _invoice(service: InvoicingService, customer: str = "acme") -> str:
    invoice = service.issue_invoice(
        customer_id=customer,
        issue_date=date(2026, 1, 1),
        due_date=date(2026, 1, 31),
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("100.00"))],
    )
    return invoice.id


def test_batch_uses_service_and_records_duplicates(service: InvoicingService):
    first_id = _invoice(service)
    second_id = service.issue_invoice(
        customer_id="acme",
        issue_date=date(2026, 1, 1),
        due_date=date(2026, 2, 28),
        lines=[InvoiceLine("Support", Decimal("1"), Decimal("200.00"))],
    ).id
    reconciler = BatchReconciler(service)

    report = reconciler.process_rows(
        [
            {
                "customer_id": "acme",
                "amount": "110.00",
                "idempotency_key": "batch-1",
                "invoice_ids": [first_id],
            },
            {
                "customer_id": "acme",
                "amount": "50.00",
                "idempotency_key": "batch-2",
                "invoice_ids": [second_id],
            },
            {
                "customer_id": "acme",
                "amount": "50.00",
                "idempotency_key": "batch-2",
                "invoice_ids": [second_id],
            },
        ]
    )

    assert report.processed == 3
    assert report.settled == 2
    assert report.duplicates == 1
    assert report.rejected == 0
    assert service.get_invoice(first_id).status == "paid"
    assert service.get_invoice(second_id).status == "partially_paid"


def test_batch_json_payload_seeds_invoices(service: InvoicingService, tmp_path: Path):
    payload = {
        "invoices": [
            {
                "id": "INV-BATCH",
                "customer_id": "beta",
                "issue_date": "2026-03-01",
                "due_date": "2026-03-31",
                "lines": [{"description": "Widget", "quantity": "2", "unit_price": "25.00"}],
            }
        ],
        "payments": [{"customer_id": "beta", "amount": "55.00", "idempotency_key": "json-1"}],
    }
    path = tmp_path / "payments.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    report = BatchReconciler(service).process_file(path)

    assert report.settled == 1
    assert service.get_invoice("INV-BATCH").status == "paid"
