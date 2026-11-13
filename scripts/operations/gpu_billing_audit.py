"""Read-only Modal environment billing audit. No GPU calls or USD hard stop.

Reports provider-metered environment cost; does NOT compute per-request
charges, final invoice totals or enforce spend. Provider-side budgets remain
separately configured in Modal.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from decimal import Decimal, InvalidOperation


def positive_amount(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise argparse.ArgumentTypeError("Expected a USD decimal") from exc
    if not amount.is_finite() or amount <= 0:
        raise argparse.ArgumentTypeError("Expected a positive finite USD decimal")
    return amount


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--month", required=True, help="Provider calendar month YYYY-MM")
    parser.add_argument("--warn-usd", type=positive_amount, default=None)
    args = parser.parse_args(argv)

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", args.environment):
        parser.error("Invalid Modal environment")
    if not re.fullmatch(r"20\d\d-(?:0[1-9]|1[0-2])", args.month):
        parser.error("Invalid month; expected YYYY-MM")

    command = [
        "modal", "environment", "billing", "summary", args.environment,
        "--for", args.month, "--json",
    ]
    try:
        proc = subprocess.run(
            command, capture_output=True, text=True, timeout=40, check=False,
        )
        if proc.returncode != 0:
            raise ValueError("Provider billing unavailable")
        data = json.loads(proc.stdout)
        if not isinstance(data, dict):
            raise ValueError("Invalid billing data")
        raw = data["metered_cost"]
        if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
            raise ValueError("Invalid provider cost type")
        cost = Decimal(str(raw))
        if not cost.is_finite() or cost < 0:
            raise ValueError("Invalid provider cost")
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired,
            InvalidOperation, json.JSONDecodeError):
        # Never reveal CLI stderr, credentials, or unexpected provider fields.
        print(json.dumps({"status": "provider_billing_unavailable", "hard_stop": False}))
        return 2

    exceeded = args.warn_usd is not None and cost >= args.warn_usd
    print(json.dumps({
        "status": "warning_threshold_reached" if exceeded else "report_only",
        "source": "modal_environment_billing_summary",
        "environment": args.environment,
        "month": args.month,
        "metered_cost_usd": str(cost),
        "warning_threshold_usd": str(args.warn_usd) if args.warn_usd else None,
        "warning_threshold_reached": bool(exceeded),
        "final_invoice_verified": False,
        "provider_hard_stop_enforced_by_this_script": False,
    }))
    return 3 if exceeded else 0


if __name__ == "__main__":
    raise SystemExit(main())
