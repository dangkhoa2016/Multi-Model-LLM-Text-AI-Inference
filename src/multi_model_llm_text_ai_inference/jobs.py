"""Owned durable jobs with fenced attempts and operator-only maintenance.

No raw inputs are persisted. Unknown dispatch/execution outcomes are never retried.
Private GPU mode requires explicit opt-in; durable run metadata contains no raw inputs.
"""
from __future__ import annotations

import hashlib
import json
import threading
import uuid
from contextlib import nullcontext
from datetime import timedelta
from typing import cast

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from .config import Settings
from .database import ClientQuota, Job, ModelQuota, Run, UsageWindow, utcnow
from .engines.mock import evaluate_mock
from .telemetry import postgres_lifecycle_metrics
from .registry import (MODELS, CPU_EXECUTION_MODES, LEGACY_GPU_MODELS,
                       ExecutionRoute, resolve_execution_route)


class IdempotencyMismatch(Exception):
    pass


class ModelAdmissionError(Exception):
    pass


class RetryNotAllowed(Exception):
    pass


class JobNotFound(Exception):
    """Missing or foreign job; never reveal ownership via API."""
    pass


def digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# Dollar sign cannot appear in validated API client IDs; this is a reserved
# internal accounting identity shared across all gateway processes using one DB.
GPU_GLOBAL_QUOTA_CLIENT = "$gpu-global$"
GPU_GLOBAL_RESERVATION_SCOPE = "gpu_daily_reservations"

ACTIVE = frozenset(("queued", "dispatching", "running", "dispatch_uncertain", "execution_uncertain"))
TERMINAL = frozenset(("completed", "failed"))


def latest_runs(runs: list[Run]) -> list[Run]:
    recent: dict[str, Run] = {}
    for run in runs:
        previous = recent.get(run.model_id)
        if previous is None or run.attempt_count > previous.attempt_count:
            recent[run.model_id] = run
    return sorted(recent.values(), key=lambda run: run.model_id)


def refresh_job(job: Job) -> None:
    states = {run.status for run in latest_runs(job.runs)}
    if not states:
        job.status = "queued"
    elif "execution_uncertain" in states:
        job.status = "execution_uncertain"
    elif "dispatch_uncertain" in states:
        job.status = "dispatch_uncertain"
    elif "running" in states:
        job.status = "running"
    elif "dispatching" in states:
        job.status = "dispatching"
    elif "queued" in states:
        job.status = "queued"
    elif states == {"completed"}:
        job.status = "completed"
    elif states == {"failed"}:
        job.status = "failed"
    else:
        job.status = "partial_failed"
    job.updated_at = utcnow()


class JobStore:
    def __init__(self, session_factory, settings: Settings | None):
        self.session_factory = session_factory
        self.settings = settings
        bind = self.session_factory.kw["bind"]
        # SQLite StaticPool uses one DB-API connection; serialize all operations
        # for local demonstrations. PostgreSQL concurrency uses DB row locks/CAS.
        self.connection_lock = (threading.RLock() if bind.dialect.name == "sqlite"
                                else nullcontext())
        self.local_admission_lock = (self.connection_lock if bind.dialect.name == "sqlite"
                                     else nullcontext())

    @staticmethod
    def _lock_row(session, row_cls, key: str):
        row = session.get(row_cls, key)
        if row is None:
            try:
                with session.begin_nested():
                    session.add(row_cls(**{("client_id" if row_cls is ClientQuota else "model_id"): key}))
                    session.flush()
            except IntegrityError:
                pass  # Another gateway created the unique lock row.
        column = row_cls.client_id if row_cls is ClientQuota else row_cls.model_id
        return session.scalar(select(row_cls).where(column == key).with_for_update())

    def _get_owned(self, session, client_id: str, *, job_id=None, request_id=None, lock=False):
        statement = select(Job).options(selectinload(Job.runs)).where(Job.client_id == client_id)
        statement = statement.where(Job.id == job_id) if job_id else statement.where(Job.request_id == request_id)
        return session.scalar(statement.with_for_update() if lock else statement)

    def view(self, job: Job) -> dict:
        def run_view(run: Run) -> dict:
            metrics = json.loads(run.metrics_json) if run.metrics_json else None
            recorded = metrics.get("mock") if isinstance(metrics, dict) else None
            route = self._stored_route(run)
            mode = route.execution_mode if route is not None else None
            if mode in CPU_EXECUTION_MODES:
                is_mock = True if recorded is not False else None
            elif mode in LEGACY_GPU_MODELS:
                is_mock = False if recorded is not True else None
            elif run.execution_mode is None:
                is_mock = recorded if run.status == "completed" and type(recorded) is bool else None
            else:
                is_mock = None
            return {
                "run_id": run.id, "status": run.status, "model_used": run.model_id,
                "model_revision": run.model_revision, "quantization": run.quantization,
                "attempt": run.attempt_count, "mock": is_mock,
                "result": json.loads(run.result_json) if run.result_json else None,
                "metrics": metrics,
                "effective_model_config": json.loads(run.config_json) if run.config_json else None,
                "error_code": run.error_code,
            }
        runs = [run_view(run) for run in sorted(job.runs, key=lambda run: (run.model_id, run.attempt_count))]
        latest = latest_runs(job.runs)
        single = run_view(latest[0]) if len(latest) == 1 else None
        return {
            "job_id": job.id, "request_id": job.request_id, "kind": job.kind,
            "status": job.status, "purpose": job.purpose, "model_requested": job.model_requested,
            "model_used": single["model_used"] if single else None,
            "prompt_sha256": job.prompt_sha256, "config_sha256": job.config_sha256,
            "mock": single["mock"] if single else (
                None if not runs or any(run["mock"] is None for run in runs)
                else all(run["mock"] for run in runs)),
            "result": single["result"] if single else None,
            "metrics": single["metrics"] if single else None,
            "runs": runs, "created_at": job.created_at.isoformat(),
        }

    def _admit(self, session, client_id: str, models: list[str], *, is_retry: bool = False,
               revives_parent: bool = False) -> None:
        if self.settings is None:
            raise RuntimeError("Operator/worker store cannot accept new job submissions")
        # Admission does not enforce request, rate, concurrency, or daily GPU quotas.
        # Keep client/model row locks for atomic idempotency and job ownership.
        # Each run is still individually fenced; uncertain calls are never replayed.
        self._lock_row(session, ClientQuota, client_id)
        for model_id in sorted(set(models)):
            self._lock_row(session, ModelQuota, model_id)

    @staticmethod
    def _model_configs(payload: dict, models: list[str]) -> dict[str, dict]:
        shared = payload.get("model_config") or {}
        overrides = payload.get("model_configs") or {}
        requested = payload.get("models") or [payload.get("model", models[0])]
        return {resolved: dict(shared | overrides.get(requested[index], {}) |
                               overrides.get(resolved, {}))
                for index, resolved in enumerate(models)}

    def submit(self, *, client_id: str, request_id: str, idempotency_key: str | None,
               payload: dict, models: list[str], kind: str) -> tuple[dict, bool]:
        prompt_hash = digest(payload["messages"])
        configs = self._model_configs(payload, models)
        # Stop strings are request-only for CPU mock: they may contain
        # user text, and the synthetic worker never consumes them.
        # Retain full config only transiently for hashing/idempotency.
        safe_configs = {
            model_id: {key: val for key, val in config.items() if key != "stop"}
            for model_id, config in configs.items()
        }
        config_hash = digest({"model_configs": configs, "response_format": payload["response_format"],
                              "context": payload.get("context")})
        fingerprint = digest({"kind": kind, "payload": payload})
        with self.local_admission_lock, self.session_factory() as session:
            # Lock client row BEFORE idempotency query: concurrent submissions
            # with the same identity then observe committed winner consistently.
            self._lock_row(session, ClientQuota, client_id)
            same_request = self._get_owned(session, client_id, request_id=request_id)
            same_key = session.scalar(select(Job).options(selectinload(Job.runs)).where(
                Job.client_id == client_id, Job.idempotency_key == idempotency_key,
            )) if idempotency_key else None
            existing = same_request or same_key
            if existing:
                if (existing.fingerprint != fingerprint or
                        (same_request and same_key and same_request.id != same_key.id) or
                        (idempotency_key is not None and existing.idempotency_key != idempotency_key)):
                    raise IdempotencyMismatch("Request ID or idempotency key reused with different payload")
                return self.view(existing), False
            if self.settings is None:
                raise RuntimeError("Operator/worker store cannot accept new job submissions")
            try:
                routes = {model_id: self.settings.resolve_route(model_id) for model_id in models}
            except (KeyError, ValueError):
                raise ModelAdmissionError("Unknown, disabled, or unsupported model") from None
            if self.settings.is_gpu_gateway:
                from .dispatcher import validate_gpu_payload
                if (kind != "generation" or len(models) != 1
                        or not validate_gpu_payload(payload, model_id=models[0],
                                                    execution_mode=routes[models[0]].execution_mode)):
                    raise ModelAdmissionError("Unsupported request for the selected GPU route")
            self._admit(session, client_id, models)
            job = Job(id=str(uuid.uuid4()), client_id=client_id, request_id=request_id,
                      idempotency_key=idempotency_key, fingerprint=fingerprint,
                      kind=kind, purpose=payload["purpose"],
                      model_requested=payload.get("model", ",".join(payload.get("models", []))),
                      status="queued", prompt_sha256=prompt_hash, config_sha256=config_hash)
            # Only newly accepted, single GPU jobs carry DB-clock provenance.
            # Historical app-clock jobs and CPU retries are never backfilled.
            db_clock = self.settings.is_gpu_gateway and session.get_bind().dialect.name == "postgresql"
            if db_clock:
                job.created_at = session.scalar(select(func.clock_timestamp()))
            for model_id in models:
                model = MODELS[model_id]
                job.runs.append(Run(id=str(uuid.uuid4()), model_id=model_id,
                                    model_revision=model.revision, quantization=model.quantization,
                                    config_json=json.dumps(safe_configs[model_id], sort_keys=True),
                                    status="queued", attempt_count=1,
                                    lifecycle_clock="pg_created" if db_clock else None,
                                    **routes[model_id].durable_identity()))
            session.add(job)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                existing = self._get_owned(session, client_id, request_id=request_id)
                if existing is None and idempotency_key:
                    existing = session.scalar(select(Job).options(selectinload(Job.runs)).where(
                        Job.client_id == client_id, Job.idempotency_key == idempotency_key))
                if (not existing or existing.fingerprint != fingerprint or
                        (idempotency_key is not None and existing.idempotency_key != idempotency_key)):
                    raise IdempotencyMismatch("Conflicting request or idempotency key") from None
                return self.view(existing), False
            return self.view(job), True

    def queued_run_ids(self, job_id: str) -> list[str]:
        with self.connection_lock, self.session_factory() as session:
            return list(session.scalars(select(Run.id).where(
                Run.job_id == job_id, Run.status == "queued")).all())

    @staticmethod
    def _stored_route(run: Run | None) -> ExecutionRoute | None:
        if run is None or run.execution_mode is None:
            return None
        try:
            route = resolve_execution_route(
                run.model_id, mode=run.execution_mode,
                worker_environment=run.worker_environment,
                gpu_ornith_enabled=True, gpu_nanbeige_enabled=True,
            )
        except (KeyError, ValueError):
            return None
        if (run.model_revision != route.revision or run.quantization != route.quantization
                or any(getattr(run, key) != val for key, val in route.durable_identity().items())):
            return None
        return route

    def route_for_run(self, run_id: str) -> ExecutionRoute | None:
        with self.connection_lock, self.session_factory() as session:
            return self._stored_route(session.get(Run, run_id))

    @staticmethod
    def _route_conditions(route: ExecutionRoute) -> list:
        return [Run.model_id == route.model_id, Run.model_revision == route.revision,
                Run.quantization == route.quantization,
                *(getattr(Run, key) == val for key, val in route.durable_identity().items())]

    @staticmethod
    def _unclaimed_queued_conditions(
        run_id: str, *, expected_job_id: str | None = None, minimum_age_seconds: int = 0,
    ) -> list:
        """Prove a run is still queued and has no recorded execution/dispatch side effects.

        The claim must be an atomic compare-and-swap: a preview alone cannot
        authorize a second dispatcher racing with another gateway.
        """
        if minimum_age_seconds < 0 or (minimum_age_seconds and not expected_job_id):
            raise ValueError("Recovery requires a job ID and nonnegative age")
        conditions = [
            Run.id == run_id, Run.status == "queued",
            Run.claim_token.is_(None), Run.dispatch_claimed_at.is_(None),
            Run.started_at.is_(None), Run.finished_at.is_(None),
            Run.modal_call_id.is_(None), Run.result_json.is_(None),
            Run.metrics_json.is_(None),
        ]
        if expected_job_id is not None:
            conditions.append(Run.job_id == expected_job_id)
        if minimum_age_seconds:
            cutoff = utcnow() - timedelta(seconds=minimum_age_seconds)
            conditions.append(Run.job_id.in_(
                select(Job.id).where(Job.updated_at <= cutoff)
            ))
        return conditions

    def note_unclaimed_dispatch_failure(self, job_id: str) -> int:
        """Record a generic pre-claim dispatcher error, never mutate claimed runs.

        No provider call can have been issued by a conforming dispatcher when
        the durable claim token and every execution marker are still absent.
        This diagnostic is not authorization to auto-retry the request.
        """
        with self.connection_lock, self.session_factory() as session:
            result = session.execute(
                update(Run).where(
                    Run.job_id == job_id, Run.status == "queued",
                    Run.claim_token.is_(None), Run.dispatch_claimed_at.is_(None),
                    Run.started_at.is_(None), Run.finished_at.is_(None),
                    Run.modal_call_id.is_(None), Run.result_json.is_(None),
                    Run.metrics_json.is_(None),
                ).values(error_code=case(
                    (Run.execution_mode.in_(CPU_EXECUTION_MODES), "CPU_DISPATCH_NOT_CLAIMED"),
                    (Run.execution_mode.in_(tuple(LEGACY_GPU_MODELS)), "GPU_DISPATCH_NOT_CLAIMED"),
                    else_="UNKNOWN_DISPATCH_NOT_CLAIMED"))
            )
            session.commit()
            return result.rowcount

    def queued_recovery_eligible(
        self, job_id: str, run_id: str, *, minimum_age_seconds: int = 300,
    ) -> bool:
        """Operator dry-run; no dispatch, provider call or state change."""
        if minimum_age_seconds < 60:
            raise ValueError("Recovery age must be at least 60 seconds")
        with self.connection_lock, self.session_factory() as session:
            clauses = self._unclaimed_queued_conditions(
                run_id, expected_job_id=job_id, minimum_age_seconds=minimum_age_seconds,
            )
            route = self._stored_route(session.get(Run, run_id))
            if route is None or route.execution_mode not in CPU_EXECUTION_MODES:
                return False
            return session.scalar(select(Run.id).where(*clauses, *self._route_conditions(route))) is not None

    def claim_run(
        self, run_id: str, *, expected_job_id: str | None = None,
        minimum_age_seconds: int = 0, expected_route: ExecutionRoute | None = None,
    ) -> str | None:
        """Atomically fence the first and only dispatch, including operator recovery."""
        route = self.route_for_run(run_id)
        if route is None or (expected_route is not None and expected_route != route):
            return None
        if expected_route is None:
            # Direct gateway callers must be authorized for this exact route.
            if self.settings is None:
                return None
            try:
                if self.settings.resolve_route(route.model_id) != route:
                    return None
            except (KeyError, ValueError):
                return None
        if minimum_age_seconds and route.execution_mode not in CPU_EXECUTION_MODES:
            return None
        token = str(uuid.uuid4())
        clauses = self._unclaimed_queued_conditions(
            run_id, expected_job_id=expected_job_id,
            minimum_age_seconds=minimum_age_seconds,
        )
        clauses.extend(self._route_conditions(route))
        with self.connection_lock, self.session_factory() as session:
            # The update is the authorization boundary; never rely only on an
            # earlier eligibility snapshot or on an in-process mutex.
            result = session.execute(
                update(Run).where(*clauses).values(
                    status="dispatching", claim_token=token,
                    dispatch_claimed_at=utcnow(), error_code=None,
                ).returning(Run.job_id)
            )
            job_id = result.scalar_one_or_none()
            if job_id is not None:
                job = session.scalar(select(Job).options(selectinload(Job.runs)).where(
                    Job.id == job_id).with_for_update())
                refresh_job(job)
            session.commit()
            return token if job_id is not None else None

    def verify_gpu_claim(self, run_id: str, token: str, payload: dict, *,
                         expected_model_id: str = "ornith_1_5_35b_a3b") -> bool:
        """Check full ephemeral payload against a durable fenced job before GPU use.

        The input is never stored. A stolen/incorrect run ID, token or payload
        cannot authorize another run. This is intentionally read-only.
        """
        from pydantic import ValidationError
        from .schemas import GenerationRequest
        from .dispatcher import validate_gpu_payload

        try:
            data = GenerationRequest.model_validate(payload)
            normalized = data.model_dump(mode="json", by_alias=True)
        except (ValidationError, KeyError, ValueError, TypeError):
            return False

        with self.connection_lock, self.session_factory() as session:
            run = session.get(Run, run_id)
            if (run is None or run.claim_token != token or
                    run.status not in ("dispatching", "dispatch_uncertain") or
                    self._stored_route(run) is None or
                    LEGACY_GPU_MODELS.get(run.execution_mode) != expected_model_id or
                    run.model_id != expected_model_id or
                    run.quantization != MODELS[expected_model_id].quantization or
                    run.model_revision != MODELS[expected_model_id].revision):
                return False
            if not validate_gpu_payload(normalized, model_id=expected_model_id,
                                        execution_mode=run.execution_mode):
                return False
            job = session.get(Job, run.job_id)
            return bool(
                job and job.kind == "generation" and
                job.prompt_sha256 == digest(normalized["messages"]) and
                job.fingerprint == digest({"kind": "generation", "payload": normalized})
            )

    def start_run(self, run_id: str, token: str, *,
                  expected_route: ExecutionRoute | None = None,
                  expected_mode: str | None = None) -> bool:
        with self.connection_lock, self.session_factory() as session:
            record = session.get(Run, run_id)
            route = self._stored_route(record)
            if (route is None or (expected_route is not None and route != expected_route)
                    or (expected_mode is not None and route.execution_mode != expected_mode)):
                return False
            if expected_route is None and expected_mode is None:
                if self.settings is None:
                    return False
                try:
                    if self.settings.resolve_route(route.model_id) != route:
                        return False
                except (KeyError, ValueError):
                    return False
            db_clock = (record.lifecycle_clock == "pg_created"
                        and session.get_bind().dialect.name == "postgresql")
            started = session.scalar(select(func.clock_timestamp())) if db_clock else utcnow()
            result = session.execute(update(Run).where(
                Run.id == run_id, Run.claim_token == token, *self._route_conditions(route),
                Run.status.in_(("dispatching", "dispatch_uncertain")))
                .values(status="running", started_at=started,
                        lifecycle_clock="pg_started" if db_clock else None))
            if result.rowcount == 1:
                job = session.scalar(select(Job).options(selectinload(Job.runs)).where(
                    Job.id == record.job_id).with_for_update())
                refresh_job(job)
            session.commit()
            return result.rowcount == 1

    def record_provider_call(self, run_id: str, token: str, call_id: str | None) -> bool:
        with self.connection_lock, self.session_factory() as session:
            changed = session.execute(update(Run).where(
                Run.id == run_id, Run.claim_token == token,
                Run.status.in_(("dispatching", "running", "dispatch_uncertain",
                                "execution_uncertain", "completed", "failed")),
                Run.modal_call_id.is_(None))
                .values(modal_call_id=call_id))
            session.commit()
            return changed.rowcount == 1

    def finish_run(self, run_id: str, token: str, result: dict, metrics: dict) -> bool:
        with self.connection_lock, self.session_factory() as session:
            record = session.scalar(select(Run).where(Run.id == run_id))
            route = self._stored_route(record)
            if route is None:
                return False
            if (("quantization" in metrics and metrics["quantization"] != route.quantization)
                    or ("model_revision" in metrics and metrics["model_revision"] != route.revision)):
                return False
            if route.execution_mode in CPU_EXECUTION_MODES and metrics.get("mock") is False:
                return False
            if route.execution_mode in LEGACY_GPU_MODELS:
                from .native_protocol import SCHEMA_ID, canonical, validate_structured
                job = session.get(Job, record.job_id)
                if metrics.get("mock") is not False or job is None:
                    return False
                if job.purpose == "query_planning":
                    if (route.execution_mode != "modal-gpu-nanbeige-q8"
                            or result.get("type") != "json" or result.get("schema_id") != SCHEMA_ID
                            or result.get("model") != route.model_id):
                        return False
                    try:
                        value = result["json"]
                        if validate_structured(canonical(value).decode(), result) != value:
                            return False
                    except (RuntimeError, KeyError, TypeError, ValueError, RecursionError):
                        return False
                elif (result.get("type") != "text" or not isinstance(result.get("text"), str)
                      or not result["text"].strip()):
                    return False
            db_clock = (record.lifecycle_clock == "pg_started" and record.attempt_count == 1
                        and route.execution_mode in LEGACY_GPU_MODELS
                        and session.get_bind().dialect.name == "postgresql")
            finished = session.scalar(select(func.clock_timestamp())) if db_clock else utcnow()
            if db_clock:
                accepted = session.get(Job, record.job_id)
                metrics = {**metrics, **postgres_lifecycle_metrics(
                    accepted.created_at, record.started_at, finished,
                )} if accepted is not None else metrics
            outcome = session.execute(update(Run).where(
                Run.id == run_id, Run.claim_token == token, *self._route_conditions(route),
                Run.status.in_(("running", "execution_uncertain")))
                .values(status="completed", result_json=json.dumps(result, sort_keys=True),
                        metrics_json=json.dumps(metrics, sort_keys=True),
                        error_code=None, finished_at=finished))
            if outcome.rowcount != 1:
                session.rollback()
                return False
            job = session.scalar(select(Job).options(selectinload(Job.runs)).where(
                Job.id == record.job_id).with_for_update())
            refresh_job(job)
            session.commit()
            return True

    def mark_run(self, run_id: str, token: str, *, status: str, error_code: str) -> bool:
        if status not in ("failed", "dispatch_uncertain", "execution_uncertain"):
            raise ValueError("Invalid run transition")
        permitted = (("dispatching",) if status == "dispatch_uncertain"
                     else ("running",) if status == "failed"
                     else ("running",))
        with self.connection_lock, self.session_factory() as session:
            run = session.scalar(select(Run).where(Run.id == run_id))
            if run is None:
                return False
            changed = session.execute(update(Run).where(
                Run.id == run_id, Run.claim_token == token, Run.status.in_(permitted))
                .values(status=status, error_code=error_code,
                        finished_at=utcnow() if status == "failed" else None))
            if changed.rowcount != 1:
                session.rollback()
                return False
            job = session.scalar(select(Job).options(selectinload(Job.runs)).where(
                Job.id == run.job_id).with_for_update())
            refresh_job(job)
            session.commit()
            return True

    def mock_dispatch_run(
        self, run_id: str, *, expected_job_id: str | None = None,
        minimum_age_seconds: int = 0,
    ) -> bool:
        """Run exactly one claimed CPU fixture; never re-spawn a claimed attempt."""
        route = self.route_for_run(run_id)
        if route is None or route.execution_mode not in CPU_EXECUTION_MODES:
            return False
        token = self.claim_run(
            run_id, expected_job_id=expected_job_id,
            minimum_age_seconds=minimum_age_seconds, expected_route=route,
        )
        if token is None:
            return False
        if not self.start_run(run_id, token, expected_route=route):
            return True  # Outcome is no longer provable; do not reclaim.
        try:
            with self.connection_lock, self.session_factory() as session:
                run = session.get(Run, run_id)
                model_id = run.model_id if run else None
            if model_id is None:
                raise RuntimeError("Claimed run disappeared")
            result, metrics = evaluate_mock(model_id)
            self.finish_run(run_id, token, result, metrics)
        except Exception:
            # Unknown outcome keeps its capacity; no automated replay.
            self.mark_run(run_id, token, status="execution_uncertain",
                          error_code="CPU_MOCK_OUTCOME_UNKNOWN")
        return True

    def mock_dispatch(self, job_id: str) -> None:
        with self.connection_lock, self.session_factory() as session:
            job = session.scalar(select(Job).options(selectinload(Job.runs)).where(Job.id == job_id))
            queued_ids = [run.id for run in job.runs if run.status == "queued"] if job else []
        for run_id in queued_ids:
            self.mock_dispatch_run(run_id, expected_job_id=job_id)

    def retry_failed(self, client_id: str, job_id: str, run_id: str) -> dict:
        if self.settings is None:
            raise RuntimeError("Operator/worker store cannot accept retries")
        with self.local_admission_lock, self.session_factory() as session:
            job = self._get_owned(session, client_id, job_id=job_id, lock=True)
            if not job:
                raise JobNotFound("Job not found")
            selected = next((run for run in job.runs if run.id == run_id), None)
            latest = {run.model_id: run for run in latest_runs(job.runs)}
            route = self._stored_route(selected)
            if (route is None or route.execution_mode not in CPU_EXECUTION_MODES
                    or not selected or selected.status != "failed" or
                    latest.get(selected.model_id) is not selected):
                raise RetryNotAllowed("Only latest confirmed failures may be retried")
            selected_run = cast(Run, selected)
            self._admit(session, client_id, [selected_run.model_id], is_retry=True,
                        revives_parent=job.status not in ACTIVE)
            job.runs.append(Run(id=str(uuid.uuid4()), job_id=job.id,
                                model_id=selected_run.model_id, model_revision=selected_run.model_revision,
                                quantization=selected_run.quantization, config_json=selected_run.config_json,
                                status="queued", attempt_count=selected_run.attempt_count + 1,
                                **route.durable_identity()))
            refresh_job(job)
            session.commit()
            return self.view(job)

    def _consume_poll(self, session, client_id: str) -> None:
        # Legacy hook: authenticated job polling has no application quota.
        return None

    def get(self, client_id: str, job_id: str, *, poll: bool = False) -> dict | None:
        with self.connection_lock, self.session_factory() as session:
            if poll:
                self._consume_poll(session, client_id)
            job = self._get_owned(session, client_id, job_id=job_id)
            return self.view(job) if job else None

    def by_request(self, client_id: str, request_id: str, *, poll: bool = False) -> dict | None:
        with self.connection_lock, self.session_factory() as session:
            if poll:
                self._consume_poll(session, client_id)
            job = self._get_owned(session, client_id, request_id=request_id)
            return self.view(job) if job else None

    def stale_snapshot(self, *, dispatch_seconds: int = 300, running_seconds: int = 3600) -> dict:
        now = utcnow()
        with self.connection_lock, self.session_factory() as session:
            counts = session.execute(select(Run.status, func.count()).group_by(Run.status)).all()
            stale = {"dispatching": 0, "running": 0}
            for run in session.scalars(select(Run).where(
                Run.status.in_(("dispatching", "running")))):
                started = (run.dispatch_claimed_at if run.status == "dispatching" else run.started_at)
                if started and started.replace(tzinfo=started.tzinfo or now.tzinfo) < now - timedelta(
                    seconds=dispatch_seconds if run.status == "dispatching" else running_seconds
                ):
                    stale[run.status] += 1
            oldest_queued = session.scalar(select(func.min(Job.created_at)).join(Run).where(Run.status == "queued"))
            if oldest_queued is not None and oldest_queued.tzinfo is None:
                oldest_queued = oldest_queued.replace(tzinfo=now.tzinfo)
            by_status = dict(counts)
            return {
                "run_counts_by_status": by_status, "stale": stale,
                "oldest_job_with_queued_run_seconds": max(0, (now - oldest_queued).total_seconds())
                if oldest_queued is not None else None,
                "uncertain_run_count": by_status.get("dispatch_uncertain", 0)
                + by_status.get("execution_uncertain", 0),
            }

    def reconcile_stale(self, *, apply: bool = False, dispatch_seconds: int = 300,
                        running_seconds: int = 3600, job_id: str | None = None,
                        run_id: str | None = None) -> int:
        if (job_id is None) != (run_id is None) or job_id == "" or run_id == "":
            raise ValueError("Scoped reconciliation requires both job and run IDs")
        if min(dispatch_seconds, running_seconds) < 60:
            raise ValueError("Stale thresholds must be at least 60 seconds")
        now = utcnow()
        changes = 0
        statement = select(Run).where(Run.status.in_(("dispatching", "running")))
        if job_id is not None and run_id is not None:
            statement = statement.where(Run.job_id == job_id, Run.id == run_id)
        with self.connection_lock, self.session_factory() as session:
            for run in session.scalars(statement.with_for_update()):
                # Unrecognized routes are read-only; never reconcile their state.
                if self._stored_route(run) is None:
                    continue
                began = run.dispatch_claimed_at if run.status == "dispatching" else run.started_at
                if began is None or began.replace(tzinfo=began.tzinfo or now.tzinfo) >= now - timedelta(
                    seconds=dispatch_seconds if run.status == "dispatching" else running_seconds
                ):
                    continue
                changes += 1
                if apply:
                    run.status = "dispatch_uncertain" if run.status == "dispatching" else "execution_uncertain"
                    run.error_code = "STALE_OPERATOR_RECONCILIATION"
                    job = session.scalar(select(Job).options(selectinload(Job.runs)).where(
                        Job.id == run.job_id).with_for_update())
                    if job:
                        refresh_job(job)
            if apply:
                session.commit()
        return changes

    def purge_terminal(self, *, days: int, apply: bool = False, limit: int = 1000) -> int:
        if not 1 <= days <= 3650 or not 1 <= limit <= 10000:
            raise ValueError("Invalid retention bounds")
        with self.connection_lock, self.session_factory() as session:
            jobs = session.scalars(select(Job).options(selectinload(Job.runs)).where(
                Job.status.in_(("completed", "failed", "partial_failed")),
                Job.updated_at < utcnow() - timedelta(days=days),
            ).order_by(Job.updated_at, Job.id).limit(limit).with_for_update()).all()
            safe = [job for job in jobs if job.runs and all(run.status in TERMINAL for run in job.runs)]
            if apply:
                for job in safe:
                    session.delete(job)
                session.commit()
            return len(safe)

    def purge_expired_quota_windows(
        self, *, days: int = 7, apply: bool = False, limit: int = 1000,
    ) -> int:
        """Bounded operator-only maintenance; never delete active quota windows.

        No scheduled cleanup. Retain at least two days of bucket starts, safely
        beyond daily quota windows. An operator may repeat --apply in batches.
        """
        if not isinstance(days, int) or not 2 <= days <= 3650:
            raise ValueError("Quota-window retention must be between 2 and 3650 days")
        if not isinstance(limit, int) or not 1 <= limit <= 10000:
            raise ValueError("Quota-window batch limit must be between 1 and 10000")
        cutoff = int((utcnow() - timedelta(days=days)).timestamp())
        with self.connection_lock, self.session_factory() as session:
            statement = (select(UsageWindow.id).where(UsageWindow.bucket_start < cutoff)
                         .order_by(UsageWindow.bucket_start, UsageWindow.id).limit(limit))
            if apply and session.bind.dialect.name == "postgresql":
                statement = statement.with_for_update(skip_locked=True)
            ids = session.scalars(statement).all()
            if not apply:
                return len(ids)
            if not ids:
                return 0
            result = session.execute(delete(UsageWindow).where(
                UsageWindow.id.in_(ids), UsageWindow.bucket_start < cutoff,
            ))
            session.commit()
            return result.rowcount

    def metrics(self) -> dict:
        with self.connection_lock, self.session_factory() as session:
            rows = session.execute(select(Job.status, func.count()).group_by(Job.status)).all()
            gpu = bool(self.settings and self.settings.is_gpu_gateway)
            modes = set(session.scalars(select(Run.execution_mode).distinct()))
            known = CPU_EXECUTION_MODES | frozenset(LEGACY_GPU_MODELS)
            mock_only = (not gpu if not modes else
                         None if not modes.issubset(known) else modes.issubset(CPU_EXECUTION_MODES))
            report = {"job_counts_by_status": dict(rows), "scope": "all_clients",
                      "mock_only": mock_only}
            if gpu:
                report["gpu_admission_quota"] = "unlimited"
                # Existing historical usage_windows remain available for audit
                # but are no longer used for admission or spending decisions.
            return report
