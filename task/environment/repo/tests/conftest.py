"""Shared pytest fixtures for the gst_ledger project."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from gst_ledger import InvoiceLine, InvoicingService

ISSUE_DATE = date(2026, 1, 2)


@pytest.fixture()
def service() -> InvoicingService:
    return InvoicingService()


@pytest.fixture()
def invoice(service: InvoicingService):
    return service.issue_invoice(
        customer_id="acme",
        issue_date=ISSUE_DATE,
        due_date=date(2026, 1, 31),
        lines=[
            InvoiceLine("Consulting", Decimal("1"), Decimal("100.00")),
        ],
    )
