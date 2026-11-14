"""Durable CPU-only transitions. No remote calls, GPU or real model output."""
from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest

from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, Job, Run, make_engine, make_session_factory, utcnow
from multi_model_llm_text_ai_inference.jobs import JobStore, RetryNotAllowed
from multi_model_llm_text_ai_inference.quotas import QuotaExceeded


def make_store(**settings_overrides):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(owner_token="owner-private-example-012345678901", **settings_overrides)
    return JobStore(make_session_factory(engine), settings)


def submit(store, *, client_id="owner", models=None):
    models = models or ["ornith_1_5_35b_a3b"]
    payload = {
        "purpose": "general_chat", "model": models[0],
        "models": models if len(models) > 1 else [],
        "messages": [{"role": "user", "content": "A redacted private question"}],
        "model_config": {}, "response_format": {"type": "text", "schema_id": None},
        "context": None,
    }
    return store.submit(client_id=client_id, request_id=str(uuid4()),
                        idempotency_key=None, payload=payload, models=models,
                        kind="generation" if len(models) == 1 else "benchmark")[0]


def test_claim_and_completion_are_fenced_by_exact_token():
    store = make_store()
    created = submit(store)
    run_id = created["runs"][0]["run_id"]
    token = store.claim_run(run_id)
    assert token and store.claim_run(run_id) is None
    assert not store.start_run(run_id, str(uuid4()))
    assert store.start_run(run_id, token)
    assert not store.finish_run(run_id, str(uuid4()), {"secret": "bad"}, {})
    assert store.finish_run(run_id, token, {"type": "mock"}, {"input_tokens": None})
    assert not store.finish_run(run_id, token, {}, {})
    assert store.get("owner", created["job_id"])["status"] == "completed"


def test_stale_reconciliation_never_retries_and_late_completion_allowed():
    store = make_store()
    job = submit(store)
    run_id = job["runs"][0]["run_id"]
    token = store.claim_run(run_id)
    with store.session_factory() as session:
        run = session.get(Run, run_id)
        run.dispatch_claimed_at = utcnow() - timedelta(minutes=40)
        session.commit()
    assert store.reconcile_stale(apply=False) == 1
    assert store.get("owner", job["job_id"])["runs"][0]["status"] == "dispatching"
    assert store.reconcile_stale(apply=True) == 1
    assert store.get("owner", job["job_id"])["status"] == "dispatch_uncertain"
    assert store.claim_run(run_id) is None
    with pytest.raises(RetryNotAllowed):
        store.retry_failed("owner", job["job_id"], run_id)
    assert store.start_run(run_id, token)
    with store.session_factory() as session:
        run = session.get(Run, run_id)
        run.started_at = utcnow() - timedelta(hours=2)
        session.commit()
    assert store.reconcile_stale(apply=True) == 1
    assert store.get("owner", job["job_id"])["status"] == "execution_uncertain"
    assert store.finish_run(run_id, token, {"type": "mock"}, {})
    assert store.get("owner", job["job_id"])["status"] == "completed"


def test_retry_only_latest_definitively_failed_attempt():
    store = make_store(max_retry_attempts=2)
    job = submit(store)
    first = job["runs"][0]["run_id"]
    token = store.claim_run(first)
    assert store.start_run(first, token)
    assert store.mark_run(first, token, status="failed", error_code="CONFIRMED_MOCK_FAILURE")
    retry = store.retry_failed("owner", job["job_id"], first)
    assert retry["status"] == "queued"
    assert len(retry["runs"]) == 2 and retry["runs"][1]["attempt"] == 2
    with pytest.raises(RetryNotAllowed):
        store.retry_failed("owner", job["job_id"], first)
    store.mock_dispatch(job["job_id"])
    assert store.get("owner", job["job_id"])["status"] == "completed"


def test_per_client_daily_job_and_model_run_quota():
    store = make_store(max_jobs_per_day_per_client=1)
    submit(store)
    with pytest.raises(QuotaExceeded, match="jobs_per_day"):
        submit(store)
    store = make_store(max_model_runs_per_day_per_client=1)
    with pytest.raises(QuotaExceeded, match="model_runs_per_day"):
        submit(store, models=["ornith_1_5_35b_a3b", "nanbeige4_3_33b"])
    # Rejected multi-model submission must not consume a unit.
    assert submit(store)["status"] == "queued"


def test_pending_model_capacity_is_shared_among_clients():
    store = make_store(max_pending_runs_per_model=1)
    submit(store, client_id="client_a")
    with pytest.raises(QuotaExceeded, match="pending_model_runs"):
        submit(store, client_id="client_b")


def test_poll_quota_is_shared_in_database():
    store = make_store(max_job_polls_per_minute_per_client=2)
    job = submit(store)
    for _ in range(2):
        assert store.get("owner", job["job_id"], poll=True)["job_id"] == job["job_id"]
    with pytest.raises(QuotaExceeded, match="job_polls_per_minute"):
        store.by_request("owner", job["request_id"], poll=True)


def test_terminal_retention_purge_only_operator_apply():
    store = make_store()
    job = submit(store)
    store.mock_dispatch(job["job_id"])
    with store.session_factory() as session:
        record = session.get(Job, job["job_id"])
        record.updated_at = utcnow() - timedelta(days=120)
        session.commit()
    assert store.purge_terminal(days=90) == 1
    assert store.get("owner", job["job_id"]) is not None
    assert store.purge_terminal(days=90, apply=True) == 1
    assert store.get("owner", job["job_id"]) is None
