"""Command line entry point for batch payment reconciliation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .batch import BatchReconciler
from .service import InvoicingService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gst_ledger")
    subparsers = parser.add_subparsers(dest="command", required=True)

    batch = subparsers.add_parser("batch", help="batch operations")
    batch_sub = batch.add_subparsers(dest="batch_command", required=True)
    reconcile = batch_sub.add_parser("reconcile", help="reconcile a payment file")
    reconcile.add_argument("file", type=Path, help="JSON or CSV payment file")
    reconcile.add_argument(
        "--credit-policy",
        action="store_true",
        help="allow unapplied surplus to become customer credit",
    )
    reconcile.add_argument(
        "--lenient",
        action="store_true",
        help="legacy mode: accept a surplus without a credit policy",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command != "batch" or args.batch_command != "reconcile":
        raise SystemExit(2)

    service = InvoicingService(credit_policy_enabled=args.credit_policy)
    reconciler = BatchReconciler(service, enforce_balance=not args.lenient)
    try:
        report = reconciler.process_file(args.file)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    return 1 if report.rejected else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
