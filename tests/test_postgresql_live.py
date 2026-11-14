"""Optional, real PostgreSQL cross-process regression tests run by CI service.

Skipped locally unless LLM_TEXT_TEST_POSTGRESQL_URL is set. No GPU usage.
"""
from __future__ import annotations

import multiprocessing
import os
from uuid import uuid4

import pytest

from multi_model_llm_text_ai_inference.database import make_engine, verify_schema_revision


@pytest.fixture(scope="module")
def postgres_url():
    url = os.getenv("LLM_TEXT_TEST_POSTGRESQL_URL")
    if not url:
        pytest.skip("No PostgreSQL test service configured")
    if not url.startswith("postgresql+psycopg://"):
        pytest.fail("PostgreSQL test URL must use psycopg")
    engine = make_engine(url)
    try:
        verify_schema_revision(engine)
    finally:
        engine.dispose()
    return url


def _submit_from_process(url, client_id, request_id, start, output, max_pending=20, execute_mock=True):
    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import make_session_factory, make_engine
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from multi_model_llm_text_ai_inference.quotas import QuotaExceeded

    engine = make_engine(url)
    try:
        store = JobStore(make_session_factory(engine), Settings(
            owner_token="private-test-token-example-1234567", database_url=url,
            max_pending_runs_per_model=max_pending))
        payload = {
            "purpose": "general_chat", "model": "ornith_1_5_35b_a3b",
            "messages": [{"role": "user", "content": "Non-sensitive concurrency fixture"}],
            "model_config": {}, "response_format": {"type": "text", "schema_id": None},
            "context": None,
        }
        start.wait(timeout=20)
        result, created = store.submit(client_id=client_id, request_id=request_id,
                                       idempotency_key="same-key-12345678",
                                       payload=payload, models=["ornith_1_5_35b_a3b"],
                                       kind="generation")
        output.put(("ok", result["job_id"], created))
        if created and execute_mock:
            store.mock_dispatch(result["job_id"])
    except QuotaExceeded as exc:
        output.put(("quota", exc.scope))
    except Exception as exc:
        output.put(("error", type(exc).__name__))
    finally:
        engine.dispose()


def test_two_gateway_processes_share_idempotency(postgres_url):
    ctx = multiprocessing.get_context("spawn")
    client_id = "ci_" + uuid4().hex[:22]
    request_id = str(uuid4())
    barrier = ctx.Barrier(2)
    result_queue = ctx.Queue()
    processes = [ctx.Process(target=_submit_from_process,
                             args=(postgres_url, client_id, request_id, barrier, result_queue))
                 for _ in range(2)]
    for process in processes:
        process.start()
    results = [result_queue.get(timeout=45) for _ in processes]
    for process in processes:
        process.join(timeout=30)
        assert process.exitcode == 0
    assert all(result[0] == "ok" for result in results), results
    assert len({result[1] for result in results}) == 1
    assert sum(result[2] for result in results) == 1


def test_two_clients_can_queue_without_model_pending_quota(postgres_url):
    """Independent PostgreSQL gateways admit both clients despite legacy limit=1."""
    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import make_session_factory
    from multi_model_llm_text_ai_inference.jobs import JobStore

    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(2)
    result_queue = ctx.Queue()
    clients = ["ci_" + uuid4().hex[:22] for _ in range(2)]
    requests = [str(uuid4()) for _ in clients]
    workers = [ctx.Process(target=_submit_from_process,
                           args=(postgres_url, client_id, request_id,
                                 barrier, result_queue, 1, False))
               for client_id, request_id in zip(clients, requests)]
    for worker in workers:
        worker.start()
    results = [result_queue.get(timeout=45) for _ in workers]
    for worker in workers:
        worker.join(timeout=30)
        assert worker.exitcode == 0
    assert len(results) == 2
    assert all(item[0] == "ok" and item[2] is True for item in results), results
    job_ids = [item[1] for item in results]
    assert len(set(job_ids)) == 2
    engine = make_engine(postgres_url)
    try:
        store = JobStore(make_session_factory(engine), Settings(
            owner_token="private-test-token-example-1234567", database_url=postgres_url))
        for job_id in job_ids:
            owners = [client for client in clients if store.get(client, job_id) is not None]
            assert len(owners) == 1
            assert store.get(clients[1 - clients.index(owners[0])], job_id) is None
            assert store.get(owners[0], job_id)["status"] == "queued"
            # Explicit CPU-only cleanup; no Modal/GPU invoked.
            store.mock_dispatch(job_id)
            assert store.get(owners[0], job_id)["status"] == "completed"
    finally:
        engine.dispose()


def test_operator_recovery_is_fenced_across_postgresql_engines(postgres_url):
    """Two competing operators must never claim or execute the same queued run twice."""
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta

    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import Job, make_session_factory, utcnow
    from multi_model_llm_text_ai_inference.jobs import JobStore

    engines = [make_engine(postgres_url) for _ in range(2)]
    settings = Settings(owner_token="cpu-recovery-test-owner-012345678901",
                        database_url=postgres_url)
    stores = [JobStore(make_session_factory(engine), settings) for engine in engines]
    try:
        request = {
            "purpose": "general_chat", "model": "ornith_1_5_35b_a3b",
            "messages": [{"role": "user", "content": "Non-sensitive operator recovery fixture"}],
            "model_config": {}, "response_format": {"type": "text", "schema_id": None},
            "context": None,
        }
        job, created = stores[0].submit(
            client_id="ci_recovery_" + uuid4().hex[:18], request_id=str(uuid4()),
            idempotency_key="operator-recovery-" + uuid4().hex,
            payload=request, models=["ornith_1_5_35b_a3b"], kind="generation",
        )
        assert created
        job_id, run_id = job["job_id"], job["runs"][0]["run_id"]
        with stores[0].session_factory() as session:
            session.get(Job, job_id).updated_at = utcnow() - timedelta(minutes=7)
            session.commit()
        assert all(store.queued_recovery_eligible(job_id, run_id) for store in stores)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda index: stores[index].mock_dispatch_run(
                run_id, expected_job_id=job_id, minimum_age_seconds=300,
            ), range(2)))
        assert results.count(True) == 1, results
        assert results.count(False) == 1, results
        assert stores[0].get("ci_recovery_" + "invalid", job_id) is None
        assert stores[1].queued_recovery_eligible(job_id, run_id) is False
    finally:
        for engine in engines:
            engine.dispose()


def test_operator_recovery_cli_dry_run_then_apply_only_one_cpu_run(postgres_url, monkeypatch, capsys):
    """CLI recovery is explicitly identified, no automatic submit replay or Modal calls."""
    import json
    from datetime import timedelta

    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import Job, make_session_factory, utcnow
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from scripts.operations.jobs import main

    engine = make_engine(postgres_url)
    client_id = "ci_manual_" + uuid4().hex[:18]
    try:
        store = JobStore(make_session_factory(engine), Settings(
            owner_token="cpu-recovery-test-owner-012345678901",
            database_url=postgres_url,
        ))
        job, _ = store.submit(
            client_id=client_id, request_id=str(uuid4()),
            idempotency_key="operator-cli-" + uuid4().hex,
            payload={
                "purpose": "general_chat", "model": "ornith_1_5_35b_a3b",
                "messages": [{"role": "user", "content": "CPU-only CLI fixture"}],
                "model_config": {}, "response_format": {"type": "text", "schema_id": None},
                "context": None,
            }, models=["ornith_1_5_35b_a3b"], kind="generation",
        )
        job_id, run_id = job["job_id"], job["runs"][0]["run_id"]
        with store.session_factory() as session:
            session.get(Job, job_id).updated_at = utcnow() - timedelta(minutes=7)
            session.commit()
        monkeypatch.setenv("LLM_TEXT_DATABASE_URL", postgres_url)
        args = ["recover-queued", "--job-id", job_id, "--run-id", run_id]
        assert main(args) == 0
        preview = json.loads(capsys.readouterr().out)
        assert preview["eligible"] is True and preview["applied"] is False
        assert store.get(client_id, job_id)["status"] == "queued"
        assert main(args + ["--apply"]) == 0
        applied = json.loads(capsys.readouterr().out)
        assert applied["eligible"] is True and applied["applied"] is True
        assert applied["gpu_spawned"] is False and applied["provider_spawned"] is False
        assert store.get(client_id, job_id)["status"] == "completed"
        assert main(args + ["--apply"]) == 0
        repeat = json.loads(capsys.readouterr().out)
        assert repeat["eligible"] is False and repeat["applied"] is False
    finally:
        engine.dispose()


def test_production_factory_accepts_only_migrated_real_postgresql(postgres_url, monkeypatch):
    """Production must use the configured PostgreSQL DB; never create SQLite."""
    from fastapi.testclient import TestClient

    from multi_model_llm_text_ai_inference.api import production_app

    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", "production-live-test-owner-0123456789")
    monkeypatch.setenv("LLM_TEXT_DATABASE_URL", postgres_url)
    # CI uses isolated plaintext Redis; TLS validation is covered separately.
    from dataclasses import replace
    from multi_model_llm_text_ai_inference import api
    from multi_model_llm_text_ai_inference.redis_guard import RedisAccessGuard
    redis_url = os.environ.get("LLM_TEXT_TEST_REDIS_URL")
    assert redis_url, "PostgreSQL production factory test requires isolated Redis"
    monkeypatch.setenv("LLM_TEXT_REDIS_URL", "rediss://localhost:6379/0")
    monkeypatch.setenv("LLM_TEXT_REDIS_NAMESPACE", "factory-" + uuid4().hex)
    monkeypatch.setattr(api, "RedisAccessGuard", lambda settings: RedisAccessGuard(
        replace(settings, redis_url=redis_url)))
    app = production_app()
    engine = app.state.store.session_factory.kw["bind"]
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.database is not None
        with TestClient(app) as client:
            assert client.get("/health").json()["status"] == "ok"
            assert client.get("/v1/models").status_code == 200
    finally:
        engine.dispose()


def test_postgresql_quota_window_index_and_dry_run_apply(
    postgres_url, monkeypatch, capsys,
):
    """A real DB migration + bounded operator CLI, with no automatic deletion."""
    import json

    from sqlalchemy import inspect, select
    from multi_model_llm_text_ai_inference.database import (
        UsageWindow, make_session_factory, utcnow,
    )
    from scripts.operations.jobs import main

    engine = make_engine(postgres_url)
    identity = "ci_p2_maintenance_" + uuid4().hex[:18]
    try:
        inspector = inspect(engine)
        indexes = {x["name"]: x["column_names"] for x in inspector.get_indexes("runs")}
        assert indexes["ix_runs_model_status"] == ["model_id", "status"]
        indexes = {x["name"]: x["column_names"] for x in inspector.get_indexes("usage_windows")}
        assert indexes["ix_usage_windows_bucket_start"] == ["bucket_start"]
        unique = {x["name"] for x in inspector.get_unique_constraints("usage_windows")}
        assert "uq_usage_window" in unique

        # This is an operator-maintenance fixture, never a live quota bucket.
        today = int(utcnow().timestamp()) // 86400 * 86400
        with make_session_factory(engine)() as session:
            session.add_all([
                UsageWindow(client_id=identity, scope="jobs_per_day",
                            bucket_start=today - 15 * 86400, used=2),
                UsageWindow(client_id=identity, scope="jobs_per_day",
                            bucket_start=today, used=1),
            ])
            session.commit()
        monkeypatch.setenv("LLM_TEXT_DATABASE_URL", postgres_url)
        args = ["purge-windows", "--window-retention-days", "7", "--batch-limit", "1"]
        assert main(args) == 0
        preview = json.loads(capsys.readouterr().out)
        assert preview["eligible_expired_quota_windows"] == 1
        assert preview["applied"] is False
        with make_session_factory(engine)() as session:
            assert len(session.scalars(select(UsageWindow).where(
                UsageWindow.client_id == identity)).all()) == 2
        assert main(args + ["--apply"]) == 0
        deleted = json.loads(capsys.readouterr().out)
        assert deleted["eligible_expired_quota_windows"] == 1
        assert deleted["applied"] is True
        assert deleted["gpu_spawned"] is False
        with make_session_factory(engine)() as session:
            remaining = session.scalars(select(UsageWindow).where(
                UsageWindow.client_id == identity)).all()
            assert len(remaining) == 1
            assert remaining[0].bucket_start == today
    finally:
        engine.dispose()


def test_gpu_postgresql_multi_connection_claim_and_fingerprint(postgres_url):
    """Real PG: one provider claim for one request across independent engines."""
    from concurrent.futures import ThreadPoolExecutor
    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import make_session_factory, Run, Job
    from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from multi_model_llm_text_ai_inference.schemas import GenerationRequest

    settings = Settings(
        gpu_worker_environment="ornith-private",
        owner_token="private-postgres-gpu-test-token-123456",
        mode="modal-gpu-ornith", gpu_ornith_enabled=True,
        database_url=postgres_url,
        max_outstanding_jobs_per_client=1,
        max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5,
        max_model_runs_per_day_per_client=5,
    )
    engines = [make_engine(postgres_url) for _ in range(2)]
    try:
        stores = [JobStore(make_session_factory(engine), settings) for engine in engines]
        client = "gpu_p2_" + uuid4().hex[:20]
        body = GenerationRequest.model_validate({
            "request_id": str(uuid4()), "model": "finance_assistant",
            "purpose": "general_chat",
            "messages": [{"role": "user", "content": "synthetic-PG-GPU-claim"}],
            "model_config": {"max_output_tokens": 48},
        }).model_dump(mode="json", by_alias=True)
        args = dict(client_id=client, request_id=body["request_id"],
                    idempotency_key="gpu-stage-pg-idempotency-12345",
                    payload=body, models=["ornith_1_5_35b_a3b"], kind="generation")
        first, created = stores[0].submit(**args)
        assert created is True
        again, created = stores[1].submit(**args)
        assert created is False and again["job_id"] == first["job_id"]
        run_id = first["runs"][0]["run_id"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = list(pool.map(lambda store: store.claim_run(run_id), stores))
        claimed = [item for item in claims if item]
        assert len(claimed) == 1
        token = claimed[0]
        assert stores[0].verify_gpu_claim(run_id, token, body)
        assert not stores[1].verify_gpu_claim(run_id, str(uuid4()), body)
        assert execute_fenced_gpu_run(
            stores[1], run_id, token, body,
            lambda _: ({"type": "text", "text": "PG_GPU_OK"}, {"mock": False}),
        )
        assert not stores[0].start_run(run_id, token)
        assert stores[0].get(client, first["job_id"])["status"] == "completed"
        with stores[1].session_factory() as session:
            record = session.get(Run, run_id)
            parent = session.get(Job, first["job_id"])
            assert "synthetic-PG-GPU-claim" not in str(record.__dict__)
            assert "synthetic-PG-GPU-claim" not in str(parent.__dict__)
    finally:
        for engine in engines:
            engine.dispose()
