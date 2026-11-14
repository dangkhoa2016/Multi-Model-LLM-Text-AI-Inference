"""Optional PostgreSQL cross-process private GPU admission checks. CPU-only; no Modal/GPU.

Run in CI against the dedicated LLM_TEXT_TEST_POSTGRESQL_URL service.
Never point this test at any production, evidence or shared Neon database.
"""
from __future__ import annotations

import multiprocessing
import os
from uuid import uuid4

import pytest

from multi_model_llm_text_ai_inference.database import make_engine, verify_schema_revision


@pytest.fixture(scope="module")
def pg_url():
    url = os.getenv("LLM_TEXT_TEST_POSTGRESQL_URL")
    if not url:
        pytest.skip("Dedicated CI PostgreSQL test service unavailable")
    assert url.startswith("postgresql+psycopg://")
    engine = make_engine(url)
    try:
        verify_schema_revision(engine)
    finally:
        engine.dispose()
    return url


def gpu_settings(url, *, global_limit=5):
    from multi_model_llm_text_ai_inference.config import Settings
    return Settings(
        gpu_worker_environment="ornith-private",
        database_url=url, owner_token="postgresql-gpu-cpu-test-owner-0123456789",
        mode="modal-gpu-ornith", gpu_ornith_enabled=True,
        max_outstanding_jobs_per_client=1, max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5, max_model_runs_per_day_per_client=5,
        max_gpu_global_daily_reservations=global_limit,
    )


def normalized_payload(request_id):
    from multi_model_llm_text_ai_inference.schemas import GenerationRequest
    return GenerationRequest.model_validate({
        "request_id": request_id, "model": "ornith_1_5_35b_a3b",
        "messages": [{"role": "user", "content": "Synthetic CPU-only PG concurrency test"}],
        "model_config": {"temperature": 0, "max_output_tokens": 160},
    }).model_dump(mode="json", by_alias=True)


def submit_in_other_process(url, client_id, request_id, key, barrier, output, global_limit=5):
    from multi_model_llm_text_ai_inference.database import make_session_factory
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from multi_model_llm_text_ai_inference.quotas import QuotaExceeded

    engine = make_engine(url)
    try:
        store = JobStore(make_session_factory(engine), gpu_settings(url, global_limit=global_limit))
        assert barrier.wait(timeout=25) in (0, 1)
        job, created = store.submit(
            client_id=client_id, request_id=request_id, idempotency_key=key,
            payload=normalized_payload(request_id),
            models=["ornith_1_5_35b_a3b"], kind="generation",
        )
        output.put(("ok", client_id, job["job_id"], created))
    except QuotaExceeded as exc:
        output.put(("quota", client_id, exc.scope))
    except Exception as exc:
        output.put(("error", client_id, type(exc).__name__))
    finally:
        engine.dispose()


def complete_test_queued_run(store, client_id, job_id, request_id):
    """Durably complete a synthetic CPU fixture without ever invoking Modal."""
    job = store.get(client_id, job_id)
    run_id = job["runs"][0]["run_id"]
    token = store.claim_run(run_id, expected_job_id=job_id)
    assert token
    assert store.verify_gpu_claim(run_id, token, normalized_payload(request_id))
    assert store.start_run(run_id, token)
    assert store.finish_run(
        run_id, token,
        {"type": "text", "text": "SYNTHETIC", "model": "ornith_1_5_35b_a3b"},
        {"mock": False, "input_tokens": 8, "output_tokens": 2},
    )
    assert not store.start_run(run_id, token)
    assert store.get(client_id, job_id)["status"] == "completed"


def parallel_submissions(url, candidates, *, global_limit=5):
    ctx = multiprocessing.get_context("spawn")
    gate = ctx.Barrier(len(candidates))
    output = ctx.Queue()
    workers = [
        ctx.Process(
            target=submit_in_other_process,
            args=(url, client_id, request_id, key, gate, output, global_limit),
        )
        for client_id, request_id, key in candidates
    ]
    for process in workers:
        process.start()
    outcomes = [output.get(timeout=55) for _ in workers]
    for process in workers:
        process.join(timeout=30)
        assert process.exitcode == 0
    return outcomes


def cleanup_this_test_queued_jobs(store, identities):
    """Keep other PostgreSQL tests isolated if an assertion fails midway.

    Only jobs created by this test's unique synthetic client/request IDs are
    eligible. This is CPU test cleanup, not a GPU reconciliation or replay.
    """
    for client_id, request_id in identities:
        job = store.by_request(client_id, request_id)
        if job and job["status"] == "queued":
            store.mock_dispatch(job["job_id"])


def test_gpu_pg_same_client_idempotency_across_gateway_processes(pg_url):
    from multi_model_llm_text_ai_inference.database import make_session_factory
    from multi_model_llm_text_ai_inference.jobs import JobStore

    client_id = "review_" + uuid4().hex
    request_id = str(uuid4())
    key = "review-idempotency-" + uuid4().hex[:20]
    outcomes = parallel_submissions(pg_url, [(client_id, request_id, key)] * 2)
    engine = make_engine(pg_url)
    try:
        store = JobStore(make_session_factory(engine), gpu_settings(pg_url))
        assert [item[0] for item in outcomes] == ["ok", "ok"], outcomes
        assert len({item[2] for item in outcomes}) == 1
        assert sum(item[3] for item in outcomes) == 1
        complete_test_queued_run(store, client_id, outcomes[0][2], request_id)
    finally:
        try:
            cleanup_this_test_queued_jobs(store, [(client_id, request_id)])
        finally:
            engine.dispose()


def test_gpu_pg_two_clients_can_submit_concurrently_without_model_pending_quota(pg_url):
    """Independent PostgreSQL gateways admit both clients and preserve ownership."""
    from multi_model_llm_text_ai_inference.database import make_session_factory
    from multi_model_llm_text_ai_inference.jobs import JobStore

    clients = ["review_" + uuid4().hex, "review_" + uuid4().hex]
    request_ids = [str(uuid4()), str(uuid4())]
    keys = ["review-concurrent-" + uuid4().hex[:20] for _ in clients]
    candidates = list(zip(clients, request_ids, keys))
    outcomes = parallel_submissions(pg_url, candidates)
    engine = make_engine(pg_url)
    try:
        store = JobStore(make_session_factory(engine), gpu_settings(pg_url))
        assert len(outcomes) == 2
        assert all(item[0] == "ok" and item[3] is True for item in outcomes), outcomes
        assert len({item[2] for item in outcomes}) == 2, outcomes
        for status, client_id, job_id, created in outcomes:
            assert status == "ok" and created
            index = clients.index(client_id)
            other_client = clients[1 - index]
            assert store.get(other_client, job_id) is None
            assert store.get(client_id, job_id)["status"] == "queued"
            complete_test_queued_run(store, client_id, job_id, request_ids[index])
            same, created_again = store.submit(
                client_id=client_id,
                request_id=request_ids[index],
                idempotency_key=keys[index],
                payload=normalized_payload(request_ids[index]),
                models=["ornith_1_5_35b_a3b"], kind="generation",
            )
            assert not created_again and same["job_id"] == job_id
    finally:
        try:
            cleanup_this_test_queued_jobs(store, list(zip(clients, request_ids)))
        finally:
            engine.dispose()


def test_gpu_pg_no_daily_reservation_quota_across_two_processes(pg_url):
    """Legacy global-limit settings cannot reject authenticated inference."""
    from sqlalchemy import select
    from multi_model_llm_text_ai_inference.database import UsageWindow, make_session_factory, utcnow
    from multi_model_llm_text_ai_inference.jobs import GPU_GLOBAL_QUOTA_CLIENT, GPU_GLOBAL_RESERVATION_SCOPE, JobStore

    clients = ["review_" + uuid4().hex for _ in range(2)]
    request_ids = [str(uuid4()) for _ in clients]
    keys = ["global-no-cap-" + uuid4().hex[:20] for _ in clients]
    candidates = list(zip(clients, request_ids, keys))
    engine = make_engine(pg_url)
    store = JobStore(make_session_factory(engine), gpu_settings(pg_url, global_limit=1))
    try:
        now = int(utcnow().timestamp())
        bucket = now - now % 86400

        def historical_reservations():
            with store.session_factory() as session:
                return session.scalar(select(UsageWindow.used).where(
                    UsageWindow.client_id == GPU_GLOBAL_QUOTA_CLIENT,
                    UsageWindow.scope == GPU_GLOBAL_RESERVATION_SCOPE,
                    UsageWindow.bucket_start == bucket,
                )) or 0

        before = historical_reservations()
        outcomes = parallel_submissions(pg_url, candidates, global_limit=1)
        assert len(outcomes) == 2
        assert all(item[0] == "ok" and item[3] is True for item in outcomes), outcomes
        assert len({item[2] for item in outcomes}) == 2, outcomes
        assert historical_reservations() == before
        for status, client_id, job_id, created in outcomes:
            assert status == "ok" and created
            index = clients.index(client_id)
            assert store.get(clients[1 - index], job_id) is None
            complete_test_queued_run(store, client_id, job_id, request_ids[index])
        assert historical_reservations() == before
    finally:
        try:
            cleanup_this_test_queued_jobs(store, list(zip(clients, request_ids)))
        finally:
            engine.dispose()


@pytest.mark.parametrize(("model_id", "legacy"), [
    ("qwen3p8_flash_next", False), ("ornith_1_5_35b_a3b", False),
    ("nanbeige4_3_33b", False), ("muse_glimmer_30b", False),
    ("ornith_1_5_35b_a3b", True),
])
def test_postgresql_lifecycle_clock_fenced_and_not_backfilled(pg_url, model_id, legacy):
    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import Job, Run, make_session_factory
    from multi_model_llm_text_ai_inference.jobs import JobStore

    engine = make_engine(pg_url)
    factory = make_session_factory(engine)
    settings = Settings(
        mode="modal", enabled_models=(model_id,), database_url=pg_url,
        owner_token="synthetic-telemetry-pg-owner-0123456789",
        gpu_worker_environment="telemetry-cpu-fixture", max_gpu_global_daily_reservations=100000,
    )
    store = JobStore(factory, settings)
    worker = JobStore(factory, None)
    client_id = "telemetry_" + uuid4().hex
    request_id = str(uuid4())
    data = normalized_payload(request_id)
    data["model"] = model_id
    try:
        job, created = store.submit(
            client_id=client_id, request_id=request_id, idempotency_key=None,
            payload=data, models=[model_id], kind="generation",
        )
        assert created
        run_id = job["runs"][0]["run_id"]
        if legacy:
            with factory() as session:
                session.get(Run, run_id).lifecycle_clock = None
                session.commit()
        route = store.route_for_run(run_id)
        token = store.claim_run(run_id, expected_route=route)
        assert token and route
        assert not worker.start_run(run_id, str(uuid4()), expected_route=route)
        assert worker.start_run(run_id, token, expected_route=route)
        result = {"type": "text", "text": "SYNTHETIC", "model": route.model_id}
        metrics = {"mock": False, "input_tokens": 8, "output_tokens": 2}
        assert not worker.finish_run(run_id, str(uuid4()), result, metrics)
        assert worker.finish_run(run_id, token, result, metrics)
        saved = store.get(client_id, job["job_id"])
        assert saved["status"] == "completed"
        assert not worker.finish_run(run_id, token, result, metrics)
        recovered, created_again = store.submit(
            client_id=client_id, request_id=request_id, idempotency_key=None,
            payload=data, models=[route.model_id], kind="generation",
        )
        assert not created_again and recovered["metrics"] == saved["metrics"]
        with factory() as session:
            record = session.get(Run, run_id)
            parent = session.get(Job, job["job_id"])
            if legacy:
                assert record.lifecycle_clock is None
                assert "total_ms" not in saved["metrics"] and "queue_ms" not in saved["metrics"]
            else:
                assert record.lifecycle_clock == "pg_started"
                assert saved["metrics"]["lifecycle_clock"] == "postgresql"
                assert saved["metrics"]["total_ms"] == (record.finished_at-parent.created_at).total_seconds()*1000
                assert saved["metrics"]["queue_ms"] == (record.started_at-parent.created_at).total_seconds()*1000
                assert 0 <= saved["metrics"]["queue_ms"] <= saved["metrics"]["total_ms"]
    finally:
        engine.dispose()
