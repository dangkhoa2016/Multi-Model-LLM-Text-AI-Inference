#!/usr/bin/env python3
"""CPU-only PostgreSQL job inspection/reconciliation/retention.

Read-only unless --apply is explicitly supplied. Never spawns or retries work.
Only aggregated counts are printed, never prompts, tokens or client identifiers.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from multi_model_llm_text_ai_inference.database import make_engine, make_session_factory, verify_schema_revision
from multi_model_llm_text_ai_inference.jobs import JobStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "reconcile", "purge"))
    parser.add_argument("--apply", action="store_true", help="Explicit DB mutation")
    parser.add_argument("--dispatch-age-seconds", type=int, default=300)
    parser.add_argument("--running-age-seconds", type=int, default=3600)
    parser.add_argument("--retention-days", type=int, default=90)
    args = parser.parse_args(argv)
    if args.action == "snapshot" and args.apply:
        parser.error("--apply is not valid with a read-only snapshot")
    db_url = os.environ.get("LLM_TEXT_DATABASE_URL", "")
    if not db_url.startswith("postgresql+psycopg://"):
        parser.error("Set a private LLM_TEXT_DATABASE_URL pointing to PostgreSQL")
    engine = make_engine(db_url)
    try:
        verify_schema_revision(engine)
        # Ops store only uses the session factory; no authentication methods are called.
        store = JobStore(make_session_factory(engine), settings=None)
        if args.action == "snapshot":
            result = {**store.metrics(), **store.stale_snapshot()}
        elif args.action == "reconcile":
            count = store.reconcile_stale(apply=args.apply,
                                          dispatch_seconds=args.dispatch_age_seconds,
                                          running_seconds=args.running_age_seconds)
            result = {"eligible_stale_runs": count, "applied": args.apply,
                      "action": "mark_uncertain_only", "gpu_spawned": False}
        else:
            count = store.purge_terminal(days=args.retention_days, apply=args.apply)
            result = {"eligible_terminal_jobs": count, "applied": args.apply,
                      "action": "purge_terminal_only", "gpu_spawned": False}
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception:
        print("Operator check failed; details withheld to avoid logging DB credentials", file=sys.stderr)
        return 2
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
