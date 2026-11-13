#!/usr/bin/env python3
"""CPU-only PostgreSQL job inspection, reconciliation, retention and recovery.

Read-only by default. recover-queued --apply executes ONE explicitly named,
aged, never-claimed synthetic CPU run; it never calls Modal or a provider.
Claimed/uncertain runs cannot be replayed. Print aggregates/booleans only,
never prompts, tokens or client identifiers.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from uuid import UUID

from multi_model_llm_text_ai_inference.database import make_engine, make_session_factory, verify_schema_revision
from multi_model_llm_text_ai_inference.jobs import JobStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "reconcile", "purge", "purge-windows", "recover-queued"))
    parser.add_argument("--apply", action="store_true", help="Explicit DB mutation")
    parser.add_argument("--dispatch-age-seconds", type=int, default=300)
    parser.add_argument("--running-age-seconds", type=int, default=3600)
    parser.add_argument("--retention-days", type=int, default=90)
    parser.add_argument("--window-retention-days", type=int, default=7)
    parser.add_argument("--batch-limit", type=int, default=1000)
    parser.add_argument("--job-id", help="Exact job UUID for recovery or scoped reconciliation")
    parser.add_argument("--run-id", help="Exact run UUID for recovery or scoped reconciliation")
    parser.add_argument("--queued-age-seconds", type=int, default=300)
    args = parser.parse_args(argv)
    if args.action == "snapshot" and args.apply:
        parser.error("--apply is not valid with a read-only snapshot")
    job_id, run_id = None, None
    if args.action == "recover-queued" or (
        args.action == "reconcile" and (args.job_id or args.run_id)
    ):
        if not args.job_id or not args.run_id:
            parser.error("Scoped maintenance requires --job-id and --run-id")
        if args.action == "recover-queued" and args.queued_age_seconds < 60:
            parser.error("Recovery age must be at least 60 seconds")
        try:
            job_id, run_id = str(UUID(args.job_id)), str(UUID(args.run_id))
        except ValueError:
            parser.error("Maintenance IDs must be valid UUIDs")
    elif args.job_id or args.run_id:
        parser.error("--job-id and --run-id only apply to recovery or reconciliation")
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
        elif args.action == "recover-queued":
            # Explicitly local synthetic CPU work only. Never contact Modal,
            # spawn a provider worker or replay an uncertain attempt.
            eligible = store.queued_recovery_eligible(
                job_id, run_id, minimum_age_seconds=args.queued_age_seconds,
            )
            applied = (store.mock_dispatch_run(
                run_id, expected_job_id=job_id,
                minimum_age_seconds=args.queued_age_seconds,
            ) if eligible and args.apply else False)
            result = {"action": "recover_one_unclaimed_cpu_mock",
                      "eligible": eligible, "applied": applied,
                      "provider_spawned": False, "gpu_spawned": False}
        elif args.action == "reconcile":
            count = store.reconcile_stale(apply=args.apply,
                                          dispatch_seconds=args.dispatch_age_seconds,
                                          running_seconds=args.running_age_seconds,
                                          job_id=job_id, run_id=run_id)
            result = {"eligible_stale_runs": count, "applied": args.apply,
                      "action": "mark_uncertain_only", "gpu_spawned": False}
        elif args.action == "purge-windows":
            count = store.purge_expired_quota_windows(
                days=args.window_retention_days, limit=args.batch_limit, apply=args.apply,
            )
            result = {"eligible_expired_quota_windows": count,
                      "applied": args.apply, "action": "purge_expired_quota_windows_only",
                      "gpu_spawned": False}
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
