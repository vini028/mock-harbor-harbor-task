"""Scenario 8: unbacked overpayment is a blocker on API, batch, and CLI."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from helpers import (
    BatchReconciler,
    OverpaymentError,
    assert_journal_balanced,
    batch_payload,
    issue_invoice,
    journal_entry_count,
    make_service,
    net,
    run_cli,
    write_payload,
)


def test_s08_overpayment_is_rejected_without_credit_policy(tmp_path):
    """A surplus above the open balance fails atomically everywhere."""

    service = make_service(credit_policy_enabled=False)
    invoice = issue_invoice(service, unit_price="100.00")
    entries_before = journal_entry_count(service)

    with pytest.raises(OverpaymentError):
        service.settle_payment(
            customer_id="acme",
            amount="110.05",
            idempotency_key="s08-api",
        )

    assert service.list_payments() == []
    assert journal_entry_count(service) == entries_before
    assert invoice.amount_paid == Decimal("0.00")
    assert invoice.status == "issued"
    assert invoice.open_balance == Decimal("110.00")
    assert net(service, "bank") == Decimal("0.00")
    assert net(service, "accounts_receivable") == Decimal("110.00")
    assert_journal_balanced(service)

    batch_service = make_service(credit_policy_enabled=False)
    batch_invoice = issue_invoice(batch_service, unit_price="100.00")
    batch_entries_before = journal_entry_count(batch_service)
    batch_report = BatchReconciler(batch_service).process_rows(
        [
            {
                "customer_id": "acme",
                "amount": "110.05",
                "idempotency_key": "s08-batch",
            }
        ]
    )

    assert batch_report.rejected == 1
    assert batch_report.settled == 0
    assert batch_invoice.amount_paid == Decimal("0.00")
    assert journal_entry_count(batch_service) == batch_entries_before
    assert batch_service.list_payments() == []

    path = write_payload(tmp_path, batch_payload(), "s08-overpayment.json")
    completed = run_cli("batch", "reconcile", str(path), cwd=tmp_path)

    assert completed.returncode == 1, completed.stderr
    cli_report = json.loads(completed.stdout)
    assert cli_report["rejected"] == 1
    assert cli_report["settled"] == 0
    assert cli_report["results"][0]["status"] == "rejected"
