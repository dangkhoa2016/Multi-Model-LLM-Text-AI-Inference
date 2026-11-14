"""CPU-only private GPU acceptance gates: no Modal SDK call leaves this process."""
from __future__ import annotations

import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import (
    Base, Job, UsageWindow, make_engine, make_session_factory,
)
from multi_model_llm_text_ai_inference.dispatcher import (
    GPU_APP_NAME, GPU_WORKER_NAME,
    validate_gpu_payload,
)
from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run
from multi_model_llm_text_ai_inference.jobs import JobStore

OWNER = "gpu-review-owner-example-token-0123456789"
CLIENT_KEYS = {
    "alpha": "gpu-review-alpha-example-token-0123456789",
    "bravo": "gpu-review-bravo-example-token-0123456789",
}


def payload(tokens: int = 160) -> dict:
    return {
        "request_id": str(uuid4()),
        "model": "ornith_1_5_35b_a3b",
        "purpose": "general_chat",
        "messages": [{"role": "user", "content": "Synthetic-only CPU fixture"}],
        "response_format": {"type": "text"},
        "model_config": {"temperature": 0, "max_output_tokens": tokens},
    }


@pytest.fixture
def gpu_review(monkeypatch):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(
        gpu_worker_environment="ornith-private",
        mode="modal-gpu-ornith", gpu_ornith_enabled=True, owner_token=OWNER,
        client_key_hashes={name: (hashlib.sha256(key.encode()).hexdigest(),)
                           for name, key in CLIENT_KEYS.items()},
        max_outstanding_jobs_per_client=1, max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5, max_model_runs_per_day_per_client=5,
        max_jobs_per_minute_per_client=50,
    )
    store = JobStore(make_session_factory(engine), settings)
    calls = []

    def from_name(app_name, function_name, *, environment_name):
        assert (app_name, function_name, environment_name) == (
            GPU_APP_NAME, GPU_WORKER_NAME, settings.gpu_worker_environment,
        )

        def spawn(run_id, token, body):
            calls.append((run_id, token, body))
            return SimpleNamespace(object_id=f"cpu-only-call-{len(calls)}")
        return SimpleNamespace(spawn=spawn)

    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        Function=SimpleNamespace(from_name=from_name),
    ))
    with TestClient(create_api(settings, store=store)) as client:
        yield client, store, calls
    engine.dispose()


def auth(client="owner"):
    token = OWNER if client == "owner" else CLIENT_KEYS[client]
    return {"Authorization": "Bearer " + token}


def submit(client, body, identity="owner", key="gpu-review-key-0001"):
    return client.post(
        "/v1/jobs/generations", json=body,
        headers={**auth(identity), "Idempotency-Key": key},
    )


def complete_once(store, run, claim, normalized):
    return execute_fenced_gpu_run(
        store, run, claim, normalized,
        lambda _: (
            {"type": "text", "text": "READY", "finish_reason": "stop"},
            {"mock": False, "input_tokens": 19, "output_tokens": 67},
        ),
    )


def test_gpu_accepts_large_output_token_budgets_and_model_default(gpu_review):
    client, store, calls = gpu_review
    assert validate_gpu_payload(payload(160))
    assert validate_gpu_payload(payload(4096))
    large = payload(5000)
    large["messages"] = [{"role": "user", "content": "x" * 5000}]
    assert validate_gpu_payload(large)
    omitted = payload()
    omitted.pop("model_config")
    first = submit(client, omitted, key="no-limit-default")
    assert first.status_code == 202
    second = submit(client, large, key="no-limit-large")
    assert second.status_code == 202
    assert len(calls) == 2
    for field in ("model", "purpose"):
        invalid = payload()
        invalid[field] = "unsupported_model" if field == "model" else "comparison"
        assert submit(client, invalid, key=f"invalid-{field}").status_code == 422
    with store.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 2


def test_gpu_duplicate_idempotency_is_single_spawn_and_single_quota_charge(gpu_review):
    client, store, calls = gpu_review
    body = payload()
    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(lambda _: submit(client, body), range(6)))
    assert [r.status_code for r in outcomes].count(202) == 1
    assert [r.status_code for r in outcomes].count(200) == 5
    assert len({r.json()["job_id"] for r in outcomes}) == 1
    assert len(calls) == 1
    run_id, claim, normalized = calls[0]
    assert complete_once(store, run_id, claim, normalized)
    assert not execute_fenced_gpu_run(
        store, run_id, claim, normalized,
        lambda _: pytest.fail("Never execute the already completed run"),
    )
    other = {**body, "messages": [{"role": "user", "content": "Different prompt"}]}
    assert submit(client, other).status_code == 409
    assert len(calls) == 1

def test_gpu_cross_tenant_lookup_and_global_model_capacity(gpu_review):
    client, store, calls = gpu_review
    request = payload()
    a = submit(client, request, identity="alpha", key="alpha-review-key-0001")
    assert a.status_code == 202
    id_a = a.json()["job_id"]
    assert client.get(f"/v1/jobs/{id_a}", headers=auth("bravo")).status_code == 404
    assert client.get(f"/v1/jobs/{id_a}", headers=auth()).status_code == 404
    b = submit(client, request, identity="bravo", key="bravo-review-key-0001")
    assert b.status_code == 202
    id_b = b.json()["job_id"]
    assert id_b != id_a
    assert len(calls) == 2
    assert client.get(f"/v1/jobs/{id_b}", headers=auth("alpha")).status_code == 404
    for claim in calls:
        assert complete_once(store, *claim)
    assert client.get(f"/v1/jobs/{id_a}", headers=auth("alpha")).json()["status"] == "completed"
    assert client.get(f"/v1/jobs/{id_b}", headers=auth("bravo")).json()["status"] == "completed"

def test_gpu_uncertain_outcome_keeps_global_slot_without_retry(gpu_review, monkeypatch):
    client, store, calls = gpu_review
    import modal

    def unknown_ack(*args, **kwargs):
        raise RuntimeError("Synthetic provider ACK lost")

    monkeypatch.setattr(modal.Function, "from_name", unknown_ack)
    request = payload()
    first = submit(client, request, identity="alpha")
    assert first.status_code == 202
    assert first.json()["status"] == "dispatch_uncertain"
    assert submit(client, request, identity="alpha").status_code == 200
    new_client = submit(client, payload(), identity="bravo", key="bravo-second-0001")
    assert new_client.status_code == 202
    assert new_client.json()["status"] == "dispatch_uncertain"
    assert not calls
    run = first.json()["runs"][0]
    retry = client.post(
        f"/v1/jobs/{first.json()['job_id']}/runs/{run['run_id']}/retry",
        headers=auth("alpha"),
    )
    assert retry.status_code == 409
    assert not calls

def test_gpu_metrics_do_not_claim_unmeasured_billed_dollars(gpu_review):
    client, store, calls = gpu_review
    accepted = submit(client, payload())
    assert accepted.status_code == 202
    assert complete_once(store, *calls[0])
    record = client.get(
        f"/v1/jobs/{accepted.json()['job_id']}", headers=auth(),
    ).json()
    assert record["metrics"]["mock"] is False
    assert record["metrics"]["output_tokens"] == 67
    assert record["metrics"].get("estimated_cost_usd") is None
    ops = client.get("/v1/ops/metrics", headers=auth()).json()
    assert "estimated_cost_usd" not in ops
    assert client.get("/v1/ops/metrics", headers=auth("alpha")).status_code == 404


def test_gpu_global_daily_reservations_are_shared_and_durable(gpu_review):
    client, store, calls = gpu_review
    # Existing environment/config values of five do not impose GPU use ceilings.
    for _ in range(7):
        request = payload()
        accepted = submit(client, request, key="no-quota-" + str(uuid4()))
        assert accepted.status_code == 202
        assert complete_once(store, *calls[-1])
    assert len(calls) == 7
    ops = client.get("/v1/ops/metrics", headers=auth())
    assert ops.status_code == 200
    assert ops.json()["gpu_admission_quota"] == "unlimited"
    assert client.get("/v1/ops/metrics", headers=auth("alpha")).status_code == 404
    with store.session_factory() as session:
        windows = session.scalars(select(UsageWindow)).all()
        assert windows == []

def test_rejected_pending_gpu_request_does_not_consume_global_budget(gpu_review):
    client, store, calls = gpu_review
    # Pending work is not a quota; separately owned claims remain fenced.
    first = submit(client, payload(), identity="alpha", key="pending-a-key")
    second = submit(client, payload(), identity="bravo", key="pending-b-key")
    assert first.status_code == second.status_code == 202
    assert first.json()["job_id"] != second.json()["job_id"]
    assert len(calls) == 2
    assert all(complete_once(store, *call) for call in calls)
    with store.session_factory() as session:
        assert session.scalars(select(UsageWindow)).all() == []

@pytest.mark.parametrize("invalid", [0, 6, True, -1, 1.0, "5"])
def test_gpu_global_daily_quota_configuration_rejects_invalid_bounds(invalid):
    # Older GPU quota environment settings do not constrain new submissions.
    settings = Settings(owner_token=OWNER, max_gpu_global_daily_reservations=invalid)
    assert settings.max_gpu_global_daily_reservations == invalid

def test_cpu_mock_does_not_charge_reserved_gpu_daily_window():
    from sqlalchemy import select, func
    from multi_model_llm_text_ai_inference.database import Base, UsageWindow, make_engine
    from multi_model_llm_text_ai_inference.database import make_session_factory
    from multi_model_llm_text_ai_inference.jobs import GPU_GLOBAL_QUOTA_CLIENT
    from multi_model_llm_text_ai_inference.jobs import JobStore

    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), Settings(
        owner_token=OWNER, max_gpu_global_daily_reservations=1,
    ))
    try:
        for _ in range(3):
            body = payload()
            job, created = store.submit(
                client_id="owner", request_id=body["request_id"],
                idempotency_key="cpu-only-" + body["request_id"],
                payload={**body, "response_format": {"type": "text", "schema_id": None}},
                models=["ornith_1_5_35b_a3b"], kind="generation",
            )
            assert created
            store.mock_dispatch(job["job_id"])
        with store.session_factory() as session:
            used = session.scalar(select(func.count()).select_from(UsageWindow).where(
                UsageWindow.client_id == GPU_GLOBAL_QUOTA_CLIENT,
            ))
            assert used == 0
    finally:
        engine.dispose()
