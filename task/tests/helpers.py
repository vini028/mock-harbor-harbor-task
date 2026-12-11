"""Shared helpers for the eight GST invoicing scenario criteria."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

CENT = Decimal("0.01")


def _resolve_repo_root() -> Path:
    override = os.environ.get("MOCK_REPO_ROOT")
    if override:
        return Path(override).resolve()
    if Path("/app/gst_ledger").is_dir():
        return Path("/app")
    return Path(__file__).resolve().parents[2] / "app"


REPO_ROOT = _resolve_repo_root()
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from gst_ledger import (
    BatchReconciler,
    InvoiceLine,
    InvoicingAPI,
    InvoicingService,
    OverpaymentError,
)

__all__ = [
    "BatchReconciler",
    "InvoiceLine",
    "InvoicingAPI",
    "InvoicingService",
    "OverpaymentError",
    "assert_journal_balanced",
    "batch_payload",
    "issue_invoice",
    "journal_entry_count",
    "make_api",
    "make_service",
    "net",
    "run_cli",
    "write_payload",
]

ISSUE_DATE = date(2026, 1, 2)


def make_service(*, credit_policy_enabled: bool = False) -> InvoicingService:
    """Return a fresh service with a fresh ledger."""

    return InvoicingService(credit_policy_enabled=credit_policy_enabled)


def make_api(*, credit_policy_enabled: bool = False) -> InvoicingAPI:
    """Return a fresh API facade with a fresh service."""

    return InvoicingAPI(credit_policy_enabled=credit_policy_enabled)


def issue_invoice(
    service: InvoicingService,
    *,
    customer_id: str = "acme",
    unit_price: object = "100.00",
    quantity: object = "1",
    gst_rate: object = "0.10",
    issue_date: date = ISSUE_DATE,
    due_date: date | None = None,
    description: str = "Consulting",
):
    """Issue a one-line invoice with deterministic dates."""

    return service.issue_invoice(
        customer_id=customer_id,
        issue_date=issue_date,
        due_date=due_date or issue_date,
        lines=[
            InvoiceLine(
                description=description,
                quantity=Decimal(str(quantity)),
                unit_price=Decimal(str(unit_price)),
                gst_rate=Decimal(str(gst_rate)),
            )
        ],
    )


def net(service: InvoicingService, account: str) -> Decimal:
    """Signed ledger balance for an account."""

    return service.ledger.balance(account)


def assert_journal_balanced(service: InvoicingService) -> None:
    """Every posted entry balances and the whole journal nets to zero."""

    for entry in service.ledger.entries:
        assert entry.is_balanced, f"{entry.id} is unbalanced"
        assert entry.total_debit == entry.total_credit
    assert service.ledger.is_balanced()


def journal_entry_count(service: InvoicingService) -> int:
    return len(service.ledger.entries)


def write_payload(
    tmp_path: Path, payload: dict[str, Any], name: str = "payments.json"
) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run ``python -m gst_ledger`` against the selected repository."""

    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + existing if existing else "")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "gst_ledger", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def batch_payload(
    *, customer_id: str = "acme", amount: object = "110.05"
) -> dict[str, Any]:
    """A one-invoice batch payload used by rejection criteria."""

    return {
        "invoices": [
            {
                "id": "INV-OVER",
                "customer_id": customer_id,
                "issue_date": "2026-01-02",
                "due_date": "2026-01-31",
                "lines": [
                    {
                        "description": "Consulting",
                        "quantity": "1",
                        "unit_price": "100.00",
                    }
                ],
            }
        ],
        "payments": [
            {
                "customer_id": customer_id,
                "amount": str(amount),
                "idempotency_key": "batch-over-1",
            }
        ],
    }
