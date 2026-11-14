"""Offline GPU P2 tests: no Modal/GPU calls or real customer data."""
from __future__ import annotations

import sys
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, Run, Job, make_engine, make_session_factory
from multi_model_llm_text_ai_inference.dispatcher import GPU_APP_NAME, GPU_WORKER_NAME
from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run
from multi_model_llm_text_ai_inference.jobs import JobStore

OWNER = "private-gpu-owner-token-12345678"


def payload():
    return {
        "request_id": str(uuid4()), "model": "finance_assistant",
        "purpose": "general_chat",
        "messages": [{"role": "user", "content": "synthetic-private-input-sentinel"}],
        "response_format": {"type": "text"},
        "model_config": {"temperature": 0, "max_output_tokens": 48},
    }


@pytest.fixture
def gpu(monkeypatch):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(
        gpu_worker_environment="ornith-private",
        owner_token=OWNER, mode="modal-gpu-ornith", gpu_ornith_enabled=True,
        max_outstanding_jobs_per_client=1, max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5, max_model_runs_per_day_per_client=5,
    )
    store = JobStore(make_session_factory(engine), settings)
    calls = []
    def from_name(app, name, *, environment_name):
        assert (app, name, environment_name) == (GPU_APP_NAME, GPU_WORKER_NAME, settings.gpu_worker_environment)
        def spawn(run_id, token, request):
            calls.append((run_id, token, request))
            return SimpleNamespace(object_id=f"fake-gpu-{len(calls)}")
        return SimpleNamespace(spawn=spawn)
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        Function=SimpleNamespace(from_name=from_name)))
    with TestClient(create_api(settings, store=store)) as client:
        yield client, store, calls
    engine.dispose()


def post(client, body):
    return client.post("/v1/jobs/generations",
        headers={"Authorization": f"Bearer {OWNER}"}, json=body)


def test_gpu_requires_explicit_optin_and_hard_limits():
    with pytest.raises(ValueError, match="explicit"):
        Settings(owner_token=OWNER, mode="modal-gpu-ornith")
    with pytest.raises(ValueError, match="LLM_TEXT_GPU_WORKER_ENVIRONMENT"):
        Settings(owner_token=OWNER, mode="modal-gpu-ornith", gpu_ornith_enabled=True)
    assert Settings(owner_token=OWNER).mode == "mock"


def test_gpu_worker_environment_is_required_and_loaded(monkeypatch):
    for key, value in {
        "LLM_TEXT_MODE": "modal-gpu-ornith",
        "LLM_TEXT_OWNER_TOKEN": OWNER,
        "LLM_TEXT_GPU_ORNITH_ENABLED": "1",
        "LLM_TEXT_MAX_OUTSTANDING_JOBS_PER_CLIENT": "1",
        "LLM_TEXT_MAX_PENDING_RUNS_PER_MODEL": "1",
        "LLM_TEXT_MAX_JOBS_PER_DAY_PER_CLIENT": "5",
        "LLM_TEXT_MAX_MODEL_RUNS_PER_DAY_PER_CLIENT": "5",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("LLM_TEXT_GPU_WORKER_ENVIRONMENT", raising=False)
    with pytest.raises(ValueError, match="LLM_TEXT_GPU_WORKER_ENVIRONMENT"):
        Settings.from_environment()

    monkeypatch.setenv("LLM_TEXT_GPU_WORKER_ENVIRONMENT", "ornith-private")
    assert Settings.from_environment().gpu_worker_environment == "ornith-private"


def test_gpu_claim_fingerprint_idempotency_and_completion(gpu):
    client, store, calls = gpu
    request = payload()
    assert client.get("/v1/models").status_code == 200
    assert client.get("/health").json()["component"] == "gpu_gateway"
    metrics = client.get("/v1/ops/metrics",
                         headers={"Authorization": f"Bearer {OWNER}"})
    assert metrics.status_code == 200
    assert metrics.json()["mock_only"] is False
    assert calls == []
    created = post(client, request)
    assert created.status_code == 202, created.text
    assert created.json()["status"] == "dispatching"
    assert created.json()["mock"] is False
    assert len(calls) == 1
    assert post(client, request).status_code == 200
    assert len(calls) == 1
    assert post(client, payload()).status_code == 202

    run_id, claim, normalized = calls[0]
    assert store.verify_gpu_claim(run_id, claim, normalized)
    assert not store.verify_gpu_claim(run_id, str(uuid4()), normalized)
    changed = {**normalized, "messages": [{"role": "user", "content": "different"}]}
    assert not store.verify_gpu_claim(run_id, claim, changed)

    with store.session_factory() as session:
        run = session.get(Run, run_id)
        job = session.get(Job, created.json()["job_id"])
        assert "synthetic-private-input-sentinel" not in str(run.__dict__)
        assert "synthetic-private-input-sentinel" not in str(job.__dict__)

    result = {"type": "text", "text": "READY"}
    metrics = {"mock": False, "input_tokens": 12, "output_tokens": 2}
    assert execute_fenced_gpu_run(store, run_id, claim, normalized,
                                  lambda _: (result, metrics))
    assert not execute_fenced_gpu_run(
        store, run_id, claim, normalized,
        lambda _: pytest.fail("Duplicate GPU inference"))
    found = client.get(f'/v1/jobs/{created.json()["job_id"]}',
                       headers={"Authorization": f"Bearer {OWNER}"})
    assert found.json()["status"] == "completed"
    assert found.json()["mock"] is False
    assert found.json()["result"]["text"] == "READY"


def test_gpu_failure_is_uncertain_and_not_replayed(gpu):
    client, store, calls = gpu
    body = payload()
    created = post(client, body).json()
    run_id, claim, normalized = calls[0]
    def fail(_payload):
        raise RuntimeError("Simulated provider timeout")
    assert not execute_fenced_gpu_run(store, run_id, claim, normalized, fail)
    assert store.get("owner", created["job_id"])["status"] == "execution_uncertain"
    assert not execute_fenced_gpu_run(
        store, run_id, claim, normalized,
        lambda _: pytest.fail("Never execute uncertain run again"))
    assert post(client, body).status_code == 200
    assert len(calls) == 1
    response = client.post(
        f'/v1/jobs/{created["job_id"]}/runs/{run_id}/retry',
        headers={"Authorization": f"Bearer {OWNER}"})
    assert response.status_code == 409


@pytest.mark.parametrize("change", [
    {"model": "nanbeige4_3_33b"},
    {"purpose": "report_narration"},
    {"model_config": {"max_output_tokens": 0}},
    {"response_format": {"type": "json_schema", "schema_id": "finance_query_plan_v1"}},
])
def test_unqualified_gpu_inputs_rejected_before_quota_or_modal(gpu, change):
    client, store, calls = gpu
    body = {**payload(), **change}
    assert post(client, body).status_code == 422
    assert calls == []
    with store.session_factory() as session:
        from sqlalchemy import select, func
        assert session.scalar(select(func.count()).select_from(Job)) == 0


def test_gpu_rejects_multimodel_benchmark(gpu):
    client, _, calls = gpu
    body = {
        "request_id": str(uuid4()), "purpose": "comparison",
        "models": ["ornith_1_5_35b_a3b", "nanbeige4_3_33b"],
        "messages": [{"role": "user", "content": "synthetic"}],
        "opt_in": True, "max_gpu_seconds": 120,
    }
    response = client.post("/v1/jobs/benchmarks",
                           headers={"Authorization": f"Bearer {OWNER}"}, json=body)
    assert response.status_code == 422
    assert not calls


def test_gpu_claim_is_exclusive_across_parallel_starters(gpu):
    from concurrent.futures import ThreadPoolExecutor
    client, store, calls = gpu
    assert post(client, payload()).status_code == 202
    run_id, token, _ = calls[0]
    with ThreadPoolExecutor(max_workers=8) as pool:
        started = list(pool.map(lambda _: store.start_run(run_id, token), range(16)))
    assert sum(started) == 1
    assert store.mark_run(
        run_id, token, status="execution_uncertain",
        error_code="TEST_PROVIDER_OUTCOME_UNKNOWN")
    assert not store.start_run(run_id, token)


def test_remote_spawn_error_keeps_gpu_capacity_and_never_spawns_twice(gpu, monkeypatch):
    client, store, calls = gpu
    import modal
    def unavailable(*_args, **_kwargs):
        raise RuntimeError("Indeterminate Modal spawn")
    monkeypatch.setattr(modal.Function, "from_name", unavailable)
    request = payload()
    first = post(client, request)
    assert first.status_code == 202
    assert first.json()["status"] == "dispatch_uncertain"
    assert post(client, request).status_code == 200
    assert post(client, payload()).status_code == 202
    assert calls == []


def test_gpu_worker_rejects_unpinned_or_tampered_model_revision(gpu):
    client, store, calls = gpu
    assert post(client, payload()).status_code == 202
    run_id, token, body = calls[0]
    with store.session_factory() as session:
        run = session.get(Run, run_id)
        assert run.model_revision == "12393612fd4f730ff5aadc23e9b8f9648aa49ceb"
        run.model_revision = "unexpected-drift"
        session.commit()
    assert not store.verify_gpu_claim(run_id, token, body)
    assert not execute_fenced_gpu_run(
        store, run_id, token, body,
        lambda _: pytest.fail("Do not run an unpinned GPU revision"))
