"""A small in-memory double-entry ledger."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal

from .errors import UnbalancedEntry, ValidationError
from .models import JournalEntry, JournalLine, utcnow
from .money import ZERO, money


class Ledger:
    """Append-only journal with account balances.

    A positive account balance means the account carries a net debit. Revenue,
    GST payable, customer credits, and gateway fee income therefore normally
    carry negative balances in this ledger.
    """

    def __init__(self) -> None:
        self._entries: list[JournalEntry] = []
        self._balances: dict[str, Decimal] = defaultdict(lambda: ZERO)
        self._sequence = 0

    @property
    def entries(self) -> tuple[JournalEntry, ...]:
        return tuple(self._entries)

    def post(
        self,
        *,
        reference: str,
        memo: str,
        lines: Iterable[JournalLine],
        created_at: datetime | None = None,
    ) -> JournalEntry:
        cleaned: list[JournalLine] = []
        for line in lines:
            debit = money(line.debit)
            credit = money(line.credit)
            if debit < ZERO or credit < ZERO:
                raise ValidationError("journal amounts cannot be negative")
            if debit > ZERO and credit > ZERO:
                raise ValidationError("a journal line cannot have both debit and credit")
            if debit == ZERO and credit == ZERO:
                continue
            cleaned.append(JournalLine(account=line.account, debit=debit, credit=credit))

        if not cleaned:
            raise ValidationError("a journal entry must contain at least one amount")

        total_debit = money(sum((line.debit for line in cleaned), ZERO))
        total_credit = money(sum((line.credit for line in cleaned), ZERO))
        if total_debit != total_credit:
            raise UnbalancedEntry(
                f"entry for {reference!r} is unbalanced: "
                f"debits {total_debit} != credits {total_credit}"
            )

        self._sequence += 1
        entry = JournalEntry(
            id=f"JE-{self._sequence:04d}",
            reference=reference,
            memo=memo,
            lines=tuple(cleaned),
            created_at=created_at or utcnow(),
        )
        self._entries.append(entry)
        for line in entry.lines:
            self._balances[line.account] += line.debit - line.credit
        return entry

    def balance(self, account: str) -> Decimal:
        """Return the signed balance (debit positive) for ``account``."""

        return money(self._balances.get(account, ZERO))

    def trial_balance(self) -> dict[str, Decimal]:
        """Return every touched account and its signed balance."""

        return {account: money(value) for account, value in sorted(self._balances.items())}

    def is_balanced(self) -> bool:
        """Return ``True`` when the whole journal sums to zero."""

        return money(sum(self._balances.values(), ZERO)) == ZERO
