"""Batch payment reconciliation built on the same service as the API."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from .errors import DomainError
from .models import InvoiceLine
from .money import ZERO, money
from .service import InvoicingService


@dataclass(frozen=True)
class BatchLineResult:
    """Outcome for one reconciliation row."""

    index: int
    idempotency_key: str
    status: str
    payment_id: str | None
    applied_amount: Decimal
    excess_amount: Decimal
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "idempotency_key": self.idempotency_key,
            "status": self.status,
            "payment_id": self.payment_id,
            "applied_amount": f"{self.applied_amount:.2f}",
            "excess_amount": f"{self.excess_amount:.2f}",
            "error": self.error,
        }


@dataclass
class BatchReport:
    """Aggregate result of a reconciliation run."""

    results: list[BatchLineResult] = field(default_factory=list)

    @property
    def processed(self) -> int:
        return len(self.results)

    @property
    def settled(self) -> int:
        return sum(1 for item in self.results if item.status == "settled")

    @property
    def duplicates(self) -> int:
        return sum(1 for item in self.results if item.status == "duplicate")

    @property
    def rejected(self) -> int:
        return sum(1 for item in self.results if item.status == "rejected")

    def to_dict(self) -> dict[str, Any]:
        return {
            "processed": self.processed,
            "settled": self.settled,
            "duplicates": self.duplicates,
            "rejected": self.rejected,
            "results": [item.to_dict() for item in self.results],
        }


class BatchReconciler:
    """Reconcile a JSON or CSV payment file through the domain service.

    The batch path must not invent its own accounting. It calls the service for
    every row and records per-row failures instead of aborting the whole file.
    """

    def __init__(self, service: InvoicingService, *, enforce_balance: bool = False) -> None:
        self.service = service
        self.enforce_balance = enforce_balance

    def process_file(self, path: str | Path) -> BatchReport:
        source = Path(path)
        if source.suffix.lower() == ".csv":
            rows = self._read_csv(source)
            return self.process_rows(rows)
        payload = json.loads(source.read_text(encoding="utf-8"))
        return self.process_payload(payload)

    def process_payload(self, payload: Any) -> BatchReport:
        if isinstance(payload, Mapping):
            self._seed_invoices(payload.get("invoices", ()))
            rows = payload.get("payments", ())
        elif isinstance(payload, list):
            rows = payload
        else:
            raise ValueError("batch payload must be a list or an object with payments")
        return self.process_rows(rows)

    def process_rows(self, rows: Iterable[Mapping[str, Any]]) -> BatchReport:
        report = BatchReport()
        for index, row in enumerate(rows, start=1):
            key = str(row.get("idempotency_key", ""))
            try:
                result = self.service.settle_payment(
                    customer_id=str(row["customer_id"]),
                    amount=row["amount"],
                    idempotency_key=key,
                    fee=row.get("fee", ZERO),
                    gross=row.get("gross") or None,
                    invoice_ids=self._invoice_ids(row.get("invoice_ids")),
                    currency=str(row.get("currency", "AUD")),
                    enforce_balance=self.enforce_balance,
                )
            except (DomainError, KeyError, ValueError) as exc:
                report.results.append(
                    BatchLineResult(
                        index=index,
                        idempotency_key=key,
                        status="rejected",
                        payment_id=None,
                        applied_amount=ZERO,
                        excess_amount=ZERO,
                        error=str(exc),
                    )
                )
                continue

            report.results.append(
                BatchLineResult(
                    index=index,
                    idempotency_key=key,
                    status="duplicate" if result.duplicate else "settled",
                    payment_id=result.payment.id,
                    applied_amount=money(result.applied_amount),
                    excess_amount=money(result.excess_amount),
                )
            )
        return report

    # ------------------------------------------------------------------
    # Input normalisation
    # ------------------------------------------------------------------
    def _seed_invoices(self, invoices: Iterable[Mapping[str, Any]]) -> None:
        for spec in invoices:
            lines = [
                InvoiceLine(
                    description=str(line["description"]),
                    quantity=Decimal(str(line["quantity"])),
                    unit_price=Decimal(str(line["unit_price"])),
                    gst_rate=Decimal(str(line.get("gst_rate", "0.10"))),
                )
                for line in spec.get("lines", ())
            ]
            self.service.issue_invoice(
                customer_id=str(spec["customer_id"]),
                lines=lines,
                currency=str(spec.get("currency", "AUD")),
                issue_date=self._parse_date(spec.get("issue_date")),
                due_date=self._parse_date(spec.get("due_date")),
                invoice_id=str(spec["id"]) if spec.get("id") else None,
            )

    def _read_csv(self, path: Path) -> list[dict[str, Any]]:
        with path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    @staticmethod
    def _invoice_ids(value: Any) -> list[str] | None:
        if value is None or value == "":
            return None
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return [str(item) for item in value]

    @staticmethod
    def _parse_date(value: Any):
        if value in (None, ""):
            return None
        if hasattr(value, "year"):
            return value
        from datetime import date

        return date.fromisoformat(str(value))
