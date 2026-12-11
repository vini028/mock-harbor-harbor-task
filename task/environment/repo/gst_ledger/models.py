"""Data model for invoices, payments, refunds, and journal entries."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

from .money import ZERO, money


class InvoiceStatus(StrEnum):
    """Lifecycle states for an invoice."""

    ISSUED = "issued"
    PARTIALLY_PAID = "partially_paid"
    PAID = "paid"
    REFUNDED = "refunded"


@dataclass(frozen=True)
class InvoiceLine:
    """One invoice line. Unit price excludes GST."""

    description: str
    quantity: Decimal
    unit_price: Decimal
    gst_rate: Decimal = Decimal("0.10")

    @property
    def amount(self) -> Decimal:
        return money(self.quantity * self.unit_price)

    @property
    def tax(self) -> Decimal:
        return money(self.amount * self.gst_rate)

    @property
    def total(self) -> Decimal:
        return money(self.amount + self.tax)


@dataclass
class Invoice:
    """An issued invoice with accumulated payment and refund totals."""

    id: str
    customer_id: str
    currency: str
    issue_date: date
    due_date: date
    lines: tuple[InvoiceLine, ...]
    amount_paid: Decimal = ZERO
    refunded_amount: Decimal = ZERO

    @property
    def subtotal(self) -> Decimal:
        return money(sum((line.amount for line in self.lines), ZERO))

    @property
    def tax(self) -> Decimal:
        return money(sum((line.tax for line in self.lines), ZERO))

    @property
    def total(self) -> Decimal:
        return money(self.subtotal + self.tax)

    @property
    def open_balance(self) -> Decimal:
        return money(max(ZERO, self.total - self.amount_paid))

    @property
    def refundable_balance(self) -> Decimal:
        return money(max(ZERO, self.amount_paid - self.refunded_amount))

    @property
    def status(self) -> str:
        if self.total > ZERO and self.refunded_amount >= self.total:
            return InvoiceStatus.REFUNDED.value
        if self.amount_paid >= self.total:
            return InvoiceStatus.PAID.value
        if self.amount_paid > ZERO:
            return InvoiceStatus.PARTIALLY_PAID.value
        return InvoiceStatus.ISSUED.value


@dataclass(frozen=True)
class Allocation:
    """The part of a payment applied to one invoice."""

    invoice_id: str
    amount: Decimal


@dataclass
class Payment:
    """A settled payment.

    ``net_amount`` is the amount applied to invoices, ``fee_amount`` is the
    gateway surcharge charged to the customer, and ``gross_amount`` is the cash
    received. ``excess_amount`` is money left after allocation.
    """

    id: str
    customer_id: str
    currency: str
    net_amount: Decimal
    fee_amount: Decimal
    gross_amount: Decimal
    excess_amount: Decimal
    idempotency_key: str
    created_at: datetime
    allocations: list[Allocation] = field(default_factory=list)

    @property
    def applied_amount(self) -> Decimal:
        return money(sum((item.amount for item in self.allocations), ZERO))


@dataclass(frozen=True)
class Refund:
    """A refund against a paid invoice."""

    id: str
    invoice_id: str
    amount: Decimal
    reason: str
    created_at: datetime


@dataclass(frozen=True)
class SettlementResult:
    """Outcome returned by the settlement entry point."""

    payment: Payment
    duplicate: bool = False
    applied_amount: Decimal = ZERO
    excess_amount: Decimal = ZERO


@dataclass(frozen=True)
class JournalLine:
    """One debit or credit line in a journal entry."""

    account: str
    debit: Decimal = ZERO
    credit: Decimal = ZERO


@dataclass(frozen=True)
class JournalEntry:
    """A balanced double-entry journal entry."""

    id: str
    reference: str
    memo: str
    lines: tuple[JournalLine, ...]
    created_at: datetime

    @property
    def total_debit(self) -> Decimal:
        return money(sum((line.debit for line in self.lines), ZERO))

    @property
    def total_credit(self) -> Decimal:
        return money(sum((line.credit for line in self.lines), ZERO))

    @property
    def is_balanced(self) -> bool:
        return self.total_debit == self.total_credit


def utcnow() -> datetime:
    """Return a timezone-aware UTC timestamp."""

    return datetime.now(UTC)
