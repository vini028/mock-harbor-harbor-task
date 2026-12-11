"""Domain errors for the invoicing package."""

from __future__ import annotations


class DomainError(Exception):
    """Base class for all expected domain failures."""


class ValidationError(DomainError):
    """Input does not describe a valid invoice, payment, or refund."""


class NotFoundError(DomainError):
    """A requested invoice or payment does not exist."""


class InvalidAmount(ValidationError):
    """An amount is zero, negative, or otherwise unusable."""


class UnbalancedEntry(DomainError):
    """A journal entry has unequal debits and credits."""


class IdempotencyConflict(DomainError):
    """An idempotency key was reused with a different request payload."""


class OverpaymentError(DomainError):
    """A payment would leave an unapplied surplus while credit is disabled."""


class InsufficientRefundable(DomainError):
    """A refund exceeds the amount still refundable on the invoice."""
