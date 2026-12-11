# GST ledger demo

A deliberately small, self-contained Python package used to exercise GST
invoicing, payment settlement, refunds, and double-entry accounting.

The package is intentionally dependency-free at runtime. Money is always a
`Decimal` quantised to cents; floating point never enters the domain.

## Layout

- `gst_ledger/models.py` – invoices, lines, payments, refunds, journal records
- `gst_ledger/ledger.py` – append-only balanced journal
- `gst_ledger/service.py` – the single domain service used by API and batch
- `gst_ledger/api.py` – thin API facade
- `gst_ledger/batch.py` – JSON/CSV reconciliation through the same service
- `gst_ledger/__main__.py` – `python -m gst_ledger batch reconcile FILE`
- `tests/` – the project test suite

## Quick start

```bash
python -m pytest
ruff check .
python -m gst_ledger batch reconcile examples/payments.json
```

GST is 10% by default. Invoice amounts are exclusive of GST, and each line's
GST is rounded to cents before invoice totals are summed.

## Batch payload

A JSON payload may contain invoices to seed before reconciling payments:

```json
{
  "invoices": [
    {
      "id": "INV-DEMO",
      "customer_id": "acme",
      "due_date": "2026-01-31",
      "lines": [
        {"description": "Consulting", "quantity": "1", "unit_price": "100.00"}
      ]
    }
  ],
  "payments": [
    {"customer_id": "acme", "amount": "110.00", "idempotency_key": "demo-1"}
  ]
}
```

The CLI prints a JSON report and exits `1` when a row is rejected. A plain CSV
file with `customer_id,amount,idempotency_key` columns is also accepted.
