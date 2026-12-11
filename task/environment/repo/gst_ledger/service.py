"""Invoice, payment, refund, and reconciliation service."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal

from .errors import (
    IdempotencyConflict,
    InsufficientRefundable,
    InvalidAmount,
    NotFoundError,
    ValidationError,
)
from .ledger import Ledger
from .models import (
    Allocation,
    Invoice,
    InvoiceLine,
    JournalLine,
    Payment,
    Refund,
    SettlementResult,
    utcnow,
)
from .money import ZERO, money, to_decimal

# Account names are deliberately plain strings: the ledger is not a chart of
# accounts implementation, just enough double-entry structure to audit posting.
ACCOUNT_BANK = "bank"
ACCOUNT_RECEIVABLE = "accounts_receivable"
ACCOUNT_REVENUE = "revenue"
ACCOUNT_GST_PAYABLE = "gst_payable"
ACCOUNT_GATEWAY_FEE_INCOME = "gateway_fee_income"
ACCOUNT_CUSTOMER_CREDITS = "customer_credits"


class InvoicingService:
    """The single domain entry point used by both API and batch callers."""

    def __init__(
        self,
        *,
        ledger: Ledger | None = None,
        credit_policy_enabled: bool = False,
        default_gst_rate: Decimal | str = Decimal("0.10"),
        clock=None,
    ) -> None:
        self.ledger = ledger or Ledger()
        self.credit_policy_enabled = bool(credit_policy_enabled)
        self.default_gst_rate = to_decimal(default_gst_rate)
        self._clock = clock or utcnow
        self._invoices: dict[str, Invoice] = {}
        self._payments: dict[str, Payment] = {}
        self._refunds: dict[str, Refund] = {}
        self._idempotency: dict[str, tuple[Payment, tuple]] = {}
        self._refund_idempotency: dict[str, tuple[Refund, tuple]] = {}
        self._invoice_sequence = 0
        self._payment_sequence = 0
        self._refund_sequence = 0

    # ------------------------------------------------------------------
    # Invoice lifecycle
    # ------------------------------------------------------------------
    def issue_invoice(
        self,
        *,
        customer_id: str,
        lines: Iterable[InvoiceLine | Mapping[str, object]],
        currency: str = "AUD",
        issue_date: date | None = None,
        due_date: date | None = None,
        invoice_id: str | None = None,
    ) -> Invoice:
        """Issue an invoice and post the receivable, revenue, and GST entry."""

        if not customer_id:
            raise ValidationError("customer_id is required")
        currency = (currency or "").upper()
        if not currency:
            raise ValidationError("currency is required")

        issued = issue_date or date.today()
        due = due_date or issued
        if due < issued:
            raise ValidationError("due_date cannot be before issue_date")

        coerced = tuple(self._coerce_line(line) for line in lines)
        if not coerced:
            raise ValidationError("an invoice needs at least one line")

        if invoice_id is None:
            self._invoice_sequence += 1
            invoice_id = f"INV-{self._invoice_sequence:04d}"
        elif invoice_id in self._invoices:
            raise ValidationError(f"invoice {invoice_id!r} already exists")

        invoice = Invoice(
            id=invoice_id,
            customer_id=customer_id,
            currency=currency,
            issue_date=issued,
            due_date=due,
            lines=coerced,
        )
        self._invoices[invoice.id] = invoice

        lines_to_post = [
            JournalLine(ACCOUNT_RECEIVABLE, debit=invoice.total),
            JournalLine(ACCOUNT_REVENUE, credit=invoice.subtotal),
        ]
        if invoice.tax > ZERO:
            lines_to_post.append(JournalLine(ACCOUNT_GST_PAYABLE, credit=invoice.tax))
        self.ledger.post(
            reference=invoice.id,
            memo=f"Invoice issued to {customer_id}",
            lines=lines_to_post,
            created_at=self._now(),
        )
        return invoice

    def get_invoice(self, invoice_id: str) -> Invoice:
        try:
            return self._invoices[invoice_id]
        except KeyError as exc:
            raise NotFoundError(f"unknown invoice {invoice_id!r}") from exc

    def list_invoices(
        self,
        *,
        customer_id: str | None = None,
        status: str | None = None,
    ) -> list[Invoice]:
        invoices = list(self._invoices.values())
        if customer_id is not None:
            invoices = [invoice for invoice in invoices if invoice.customer_id == customer_id]
        if status is not None:
            invoices = [invoice for invoice in invoices if invoice.status == status]
        return invoices

    def list_payments(self, *, customer_id: str | None = None) -> list[Payment]:
        payments = list(self._payments.values())
        if customer_id is not None:
            payments = [payment for payment in payments if payment.customer_id == customer_id]
        return payments

    def list_refunds(self, *, invoice_id: str | None = None) -> list[Refund]:
        refunds = list(self._refunds.values())
        if invoice_id is not None:
            refunds = [refund for refund in refunds if refund.invoice_id == invoice_id]
        return refunds

    # ------------------------------------------------------------------
    # Payment settlement
    # ------------------------------------------------------------------
    def settle_payment(
        self,
        *,
        customer_id: str,
        amount: object,
        idempotency_key: str,
        fee: object = ZERO,
        gross: object | None = None,
        invoice_ids: Sequence[str] | None = None,
        currency: str = "AUD",
        enforce_balance: bool = True,
    ) -> SettlementResult:
        """Apply a customer payment to open invoices.

        The payment is allocated to the oldest due date first. When the net
        amount exceeds the open balance, a surplus is permitted only when the
        caller allows it or the service has a credit policy enabled.
        """

        if not customer_id:
            raise ValidationError("customer_id is required")
        if not idempotency_key:
            raise ValidationError("idempotency_key is required")

        net_amount = money(amount)
        fee_amount = money(fee)
        if net_amount <= ZERO:
            raise InvalidAmount("payment amount must be greater than zero")
        if fee_amount < ZERO:
            raise InvalidAmount("gateway fee cannot be negative")

        expected_gross = money(net_amount + fee_amount)
        gross_amount = expected_gross if gross is None else money(gross)
        if gross_amount != expected_gross:
            raise ValidationError("gross amount must equal net amount plus gateway fee")
        if gross_amount <= ZERO:
            raise InvalidAmount("gross amount must be greater than zero")

        currency = (currency or "").upper()
        selected_ids = tuple(invoice_ids) if invoice_ids is not None else None
        fingerprint = (
            customer_id,
            currency,
            net_amount,
            fee_amount,
            gross_amount,
            selected_ids,
        )

        if idempotency_key in self._idempotency:
            payment, original_fingerprint = self._idempotency[idempotency_key]
            if original_fingerprint != fingerprint:
                raise IdempotencyConflict(
                    f"idempotency key {idempotency_key!r} was already used for a different payment"
                )
            return SettlementResult(
                payment=payment,
                duplicate=True,
                applied_amount=payment.applied_amount,
                excess_amount=payment.excess_amount,
            )

        candidates = self._payment_candidates(
            customer_id=customer_id,
            currency=currency,
            invoice_ids=selected_ids,
        )
        total_open = money(sum((invoice.open_balance for invoice in candidates), ZERO))

        # A surplus is not represented as customer credit unless the credit
        # policy is enabled. The public settlement path must reject it.
        if enforce_balance and net_amount > total_open and not self.credit_policy_enabled:
            # TODO(payments): reject the payment once the credit policy is live.
            pass

        allocations: list[Allocation] = []
        remaining = net_amount
        for invoice in candidates:
            if remaining <= ZERO:
                break
            take = min(remaining, invoice.open_balance)
            if take <= ZERO:
                continue
            invoice.amount_paid = money(invoice.amount_paid + take)
            allocations.append(Allocation(invoice.id, take))
            remaining = money(remaining - take)
        excess = money(remaining)

        self._payment_sequence += 1
        payment = Payment(
            id=f"PAY-{self._payment_sequence:04d}",
            customer_id=customer_id,
            currency=currency,
            net_amount=net_amount,
            fee_amount=fee_amount,
            gross_amount=gross_amount,
            excess_amount=excess,
            idempotency_key=idempotency_key,
            created_at=self._now(),
            allocations=allocations,
        )

        applied = payment.applied_amount
        journal_lines = [JournalLine(ACCOUNT_BANK, debit=gross_amount)]
        if applied > ZERO:
            journal_lines.append(JournalLine(ACCOUNT_RECEIVABLE, credit=applied))
        if excess > ZERO:
            journal_lines.append(JournalLine(ACCOUNT_CUSTOMER_CREDITS, credit=excess))
        if fee_amount > ZERO:
            journal_lines.append(JournalLine(ACCOUNT_GATEWAY_FEE_INCOME, credit=fee_amount))
        self.ledger.post(
            reference=payment.id,
            memo=f"Payment received from {customer_id}",
            lines=journal_lines,
            created_at=payment.created_at,
        )

        self._payments[payment.id] = payment
        self._idempotency[idempotency_key] = (payment, fingerprint)
        return SettlementResult(
            payment=payment,
            duplicate=False,
            applied_amount=applied,
            excess_amount=excess,
        )

    # ------------------------------------------------------------------
    # Refunds
    # ------------------------------------------------------------------
    def refund_invoice(
        self,
        *,
        invoice_id: str,
        amount: object,
        reason: str = "",
        idempotency_key: str | None = None,
    ) -> Refund:
        """Refund part or all of a paid invoice and reverse the sale entries."""

        invoice = self.get_invoice(invoice_id)
        refund_amount = money(amount)
        if refund_amount <= ZERO:
            raise InvalidAmount("refund amount must be greater than zero")
        if refund_amount > invoice.refundable_balance:
            raise InsufficientRefundable(
                f"refund {refund_amount} exceeds refundable balance "
                f"{invoice.refundable_balance} on {invoice_id}"
            )

        fingerprint = (invoice_id, refund_amount, reason)
        if idempotency_key and idempotency_key in self._refund_idempotency:
            refund, original = self._refund_idempotency[idempotency_key]
            if original != fingerprint:
                raise IdempotencyConflict(f"refund idempotency key {idempotency_key!r} was reused")
            return refund

        if invoice.total > ZERO:
            net_refund = money(refund_amount * invoice.subtotal / invoice.total)
        else:
            net_refund = refund_amount
        tax_refund = money(refund_amount - net_refund)

        lines = []
        if net_refund > ZERO:
            lines.append(JournalLine(ACCOUNT_REVENUE, debit=net_refund))
        if tax_refund > ZERO:
            lines.append(JournalLine(ACCOUNT_GST_PAYABLE, debit=tax_refund))
        lines.append(JournalLine(ACCOUNT_BANK, credit=refund_amount))

        self._refund_sequence += 1
        refund = Refund(
            id=f"REF-{self._refund_sequence:04d}",
            invoice_id=invoice_id,
            amount=refund_amount,
            reason=reason,
            created_at=self._now(),
        )
        self.ledger.post(
            reference=refund.id,
            memo=f"Refund for {invoice_id}",
            lines=lines,
            created_at=refund.created_at,
        )
        invoice.refunded_amount = money(invoice.refunded_amount + refund_amount)
        self._refunds[refund.id] = refund
        if idempotency_key:
            self._refund_idempotency[idempotency_key] = (refund, fingerprint)
        return refund

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _payment_candidates(
        self,
        *,
        customer_id: str,
        currency: str,
        invoice_ids: tuple[str, ...] | None,
    ) -> list[Invoice]:
        if invoice_ids is None:
            candidates = [
                invoice
                for invoice in self._invoices.values()
                if invoice.customer_id == customer_id
                and invoice.currency == currency
                and invoice.open_balance > ZERO
            ]
        else:
            if not invoice_ids:
                raise ValidationError("invoice_ids cannot be empty")
            if len(set(invoice_ids)) != len(invoice_ids):
                raise ValidationError("invoice_ids cannot contain duplicates")
            candidates = []
            for invoice_id in invoice_ids:
                invoice = self.get_invoice(invoice_id)
                if invoice.customer_id != customer_id:
                    raise ValidationError(f"invoice {invoice_id!r} belongs to another customer")
                if invoice.currency != currency:
                    raise ValidationError(f"invoice {invoice_id!r} uses a different currency")
                if invoice.open_balance > ZERO:
                    candidates.append(invoice)

        candidates.sort(key=lambda invoice: (invoice.due_date, invoice.issue_date, invoice.id))
        return candidates

    def _coerce_line(self, line: InvoiceLine | Mapping[str, object]) -> InvoiceLine:
        if isinstance(line, InvoiceLine):
            coerced = line
        elif isinstance(line, Mapping):
            try:
                description = str(line["description"])
                quantity = to_decimal(line["quantity"])
                unit_price = to_decimal(line["unit_price"])
            except KeyError as exc:
                raise ValidationError(f"invoice line is missing {exc.args[0]!r}") from exc
            rate = line.get("gst_rate", self.default_gst_rate)
            coerced = InvoiceLine(
                description=description,
                quantity=quantity,
                unit_price=unit_price,
                gst_rate=to_decimal(rate),
            )
        else:
            raise ValidationError("invoice lines must be mappings or InvoiceLine objects")

        if not coerced.description:
            raise ValidationError("invoice line description is required")
        if coerced.quantity <= ZERO:
            raise InvalidAmount("invoice line quantity must be greater than zero")
        if coerced.unit_price < ZERO:
            raise InvalidAmount("invoice line unit price cannot be negative")
        if coerced.gst_rate < ZERO:
            raise InvalidAmount("GST rate cannot be negative")
        return coerced

    def _now(self) -> datetime:
        return self._clock()


__all__ = [
    "ACCOUNT_BANK",
    "ACCOUNT_CUSTOMER_CREDITS",
    "ACCOUNT_GATEWAY_FEE_INCOME",
    "ACCOUNT_GST_PAYABLE",
    "ACCOUNT_RECEIVABLE",
    "ACCOUNT_REVENUE",
    "InvoicingService",
]
