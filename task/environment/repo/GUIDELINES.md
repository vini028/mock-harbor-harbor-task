# Contributor guidelines

This repository is a small Python service for GST invoicing and double-entry
accounting. Keep changes narrow, explicit, and covered by tests.

## Testing

- Run `python -m pytest` from the repository root. The suite must stay green.
- Add focused tests next to the behaviour you change. Prefer constructing the
  service directly over mocking it.
- Use fixed invoice dates (`date(2026, ...)`) so tests never depend on today.
- Every monetary assertion should compare `Decimal` values, never floats.
- Batch tests must exercise the same service path as API tests.

## Lint

- Run `ruff check .` and fix every finding before handing work back.
- Run `ruff format --check .`; apply `ruff format .` when it reports changes.
- Configuration lives in `pyproject.toml` (line length 100, `py311`).
- Do not add `# noqa` comments just to silence a rule; fix the code instead.

## Style

- Use `from __future__ import annotations` and full type hints.
- Money is always a `Decimal` quantised to cents with the helpers in
  `gst_ledger.money`. Never use `float` for amounts, rates, or comparisons.
- Keep the domain service the only place that applies accounting rules. API
  and batch entry points delegate to it rather than reimplementing logic.
- Journal entries must balance exactly before they are posted.
- Raise the errors in `gst_ledger.errors` for expected failures; do not raise
  bare `Exception`.
- Keep public behaviour documented in docstrings, and keep functions small
  enough to read without scrolling.
- Prefer sorted, deterministic allocation: oldest due date first, then issue
  date, then invoice id.
