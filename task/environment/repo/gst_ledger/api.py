"""Thin API facade over the invoicing service."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from .models import Invoice, InvoiceLine, Refund, SettlementResult
from .service import InvoicingService


class InvoicingAPI:
    """Customer-facing API surface.

    The API deliberately contains no accounting rules. Every call delegates to
    :class:`InvoicingService` so API traffic and batch reconciliation cannot
    drift apart.
    """

    def __init__(self, service: InvoicingService | None = None, **service_options) -> None:
        self.service = service or InvoicingService(**service_options)

    def create_invoice(
        self,
        *,
        customer_id: str,
        lines: Iterable[InvoiceLine | Mapping[str, object]],
        currency: str = "AUD",
        issue_date: date | None = None,
        due_date: date | None = None,
    ) -> Invoice:
        return self.service.issue_invoice(
            customer_id=customer_id,
            lines=lines,
            currency=currency,
            issue_date=issue_date,
            due_date=due_date,
        )

    def collect_payment(
        self,
        *,
        customer_id: str,
        amount: object,
        idempotency_key: str,
        fee: object = 0,
        gross: object | None = None,
        invoice_ids: Sequence[str] | None = None,
        currency: str = "AUD",
    ) -> SettlementResult:
        return self.service.settle_payment(
            customer_id=customer_id,
            amount=amount,
            idempotency_key=idempotency_key,
            fee=fee,
            gross=gross,
            invoice_ids=invoice_ids,
            currency=currency,
        )

    def refund(
        self,
        *,
        invoice_id: str,
        amount: object,
        reason: str = "",
        idempotency_key: str | None = None,
    ) -> Refund:
        return self.service.refund_invoice(
            invoice_id=invoice_id,
            amount=amount,
            reason=reason,
            idempotency_key=idempotency_key,
        )

    def invoice(self, invoice_id: str) -> Invoice:
        return self.service.get_invoice(invoice_id)
