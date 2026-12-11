"""End-to-end API and CLI smoke tests."""

import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

from gst_ledger import InvoiceLine, InvoicingAPI


def test_api_facade_delegates_to_service():
    api = InvoicingAPI()
    invoice = api.create_invoice(
        customer_id="acme",
        lines=[InvoiceLine("Consulting", Decimal("1"), Decimal("100.00"))],
    )
    result = api.collect_payment(
        customer_id="acme",
        amount="110.00",
        idempotency_key="api-1",
    )
    assert result.payment.applied_amount == Decimal("110.00")
    assert api.invoice(invoice.id).status == "paid"


def test_cli_reconciles_a_payload(tmp_path: Path):
    payload = {
        "invoices": [
            {
                "id": "INV-CLI",
                "customer_id": "cli-co",
                "lines": [{"description": "Service", "quantity": "1", "unit_price": "100.00"}],
            }
        ],
        "payments": [{"customer_id": "cli-co", "amount": "110.00", "idempotency_key": "cli-1"}],
    }
    path = tmp_path / "payments.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    env = os.environ.copy()
    project_root = Path(__file__).resolve().parents[1]
    env["PYTHONPATH"] = str(project_root) + os.pathsep + env.get("PYTHONPATH", "")

    completed = subprocess.run(
        [sys.executable, "-m", "gst_ledger", "batch", "reconcile", str(path)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    report = json.loads(completed.stdout)
    assert report["settled"] == 1
    assert report["rejected"] == 0
