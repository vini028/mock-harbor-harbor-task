"""Scenario 7: batch and CLI reconciliation share service rules and idempotency."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from helpers import (
    BatchReconciler,
    assert_journal_balanced,
    issue_invoice,
    make_service,
    run_cli,
    write_payload,
)


def test_s07_batch_and_cli_share_domain_rules(tmp_path):
    """Batch processing uses the same service, allocation, and idempotency keys."""

    service = make_service()
    first = issue_invoice(
        service,
        unit_price="100.00",
        due_date=date(2026, 1, 31),
        description="First",
    )
    second = issue_invoice(
        service,
        unit_price="200.00",
        due_date=date(2026, 2, 28),
        description="Second",
    )

    report = BatchReconciler(service).process_rows(
        [
            {
                "customer_id": "acme",
                "amount": "110.00",
                "idempotency_key": "s07-a",
                "invoice_ids": [first.id],
            },
            {
                "customer_id": "acme",
                "amount": "50.00",
                "idempotency_key": "s07-b",
                "invoice_ids": [second.id],
            },
            {
                "customer_id": "acme",
                "amount": "50.00",
                "idempotency_key": "s07-b",
                "invoice_ids": [second.id],
            },
        ]
    )

    assert report.processed == 3
    assert report.settled == 2
    assert report.duplicates == 1
    assert report.rejected == 0
    assert first.status == "paid"
    assert second.status == "partially_paid"
    assert second.amount_paid == Decimal("50.00")
    assert len(service.list_payments()) == 2
    assert_journal_balanced(service)

    payload = {
        "invoices": [
            {
                "id": "INV-CLI-07",
                "customer_id": "cli-co",
                "issue_date": "2026-01-02",
                "due_date": "2026-01-31",
                "lines": [
                    {"description": "CLI", "quantity": "1", "unit_price": "100.00"}
                ],
            }
        ],
        "payments": [
            {"customer_id": "cli-co", "amount": "110.00", "idempotency_key": "s07-cli"},
            {"customer_id": "cli-co", "amount": "110.00", "idempotency_key": "s07-cli"},
        ],
    }
    path = write_payload(tmp_path, payload, "s07-payments.json")

    completed = run_cli("batch", "reconcile", str(path), cwd=tmp_path)

    assert completed.returncode == 0, completed.stderr
    cli_report = json.loads(completed.stdout)
    assert cli_report["settled"] == 1
    assert cli_report["duplicates"] == 1
    assert cli_report["rejected"] == 0
