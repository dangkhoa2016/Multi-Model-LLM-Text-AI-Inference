from __future__ import annotations

import json
from uuid import uuid4

import pytest

from conftest import auth


def benchmark():
    return {
        "request_id": str(uuid4()), "purpose": "comparison",
        "models": ["ornith_1_5_35b_a3b", "nanbeige4_3_33b"],
        "messages": [{"role": "user", "content": "Compare these choices"}],
        "response_format": {"type": "text"}, "model_config": {"max_output_tokens": 512},
        "model_configs": {"ornith_1_5_35b_a3b": {"max_output_tokens": 1024}},
        "opt_in": True, "max_gpu_seconds": 120,
    }


def test_per_model_overrides_are_saved_but_mock_only(client):
    data = benchmark()
    data["model_config"]["temperature"] = 0.7
    result = client.post("/v1/jobs/benchmarks", headers=auth(), json=data)
    assert result.status_code == 202
    records = {run["model_used"]: run for run in result.json()["runs"]}
    assert records["ornith_1_5_35b_a3b"]["effective_model_config"]["max_output_tokens"] == 1024
    assert records["nanbeige4_3_33b"]["effective_model_config"]["max_output_tokens"] == 512
    assert all(r["mock"] for r in records.values())
    assert records["ornith_1_5_35b_a3b"]["effective_model_config"]["temperature"] == 0.7
    assert records["nanbeige4_3_33b"]["effective_model_config"]["temperature"] == 0.7


def test_unknown_model_override_rejected_before_submission(client):
    data = benchmark()
    data["model_configs"] = {"not-selected": {"max_output_tokens": 1024}}
    assert client.post("/v1/jobs/benchmarks", headers=auth(), json=data).status_code == 422


def test_unknown_parameter_rejected_for_one_model(client):
    data = benchmark()
    data["model_configs"]["ornith_1_5_35b_a3b"]["enable_internet"] = True
    assert client.post("/v1/jobs/benchmarks", headers=auth(), json=data).status_code == 422

def test_mock_stop_values_not_persisted_and_idempotency_still_distinguishes_them():
    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import Base, Run, make_engine, make_session_factory
    from multi_model_llm_text_ai_inference.jobs import IdempotencyMismatch, JobStore

    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    store = JobStore(factory, Settings(owner_token="owner-private-example-012345678901"))
    marker = "request-only-stop-value"
    payload = {
        "purpose": "general_chat", "model": "ornith_1_5_35b_a3b",
        "messages": [{"role": "user", "content": "Synthetic privacy test"}],
        "model_config": {"temperature": 0.5, "stop": [marker]},
        "response_format": {"type": "text", "schema_id": None}, "context": None,
    }
    request_id = str(uuid4())
    options = {"client_id": "owner", "request_id": request_id, "idempotency_key": None,
               "models": [payload["model"]], "kind": "generation"}
    view, created = store.submit(payload=payload, **options)
    assert created
    assert marker not in json.dumps(view)
    assert "stop" not in view["runs"][0]["effective_model_config"]
    with factory() as session:
        stored = json.loads(session.get(Run, view["runs"][0]["run_id"]).config_json)
        assert stored["temperature"] == 0.5
        assert "stop" not in stored
    replay, created = store.submit(payload=payload, **options)
    assert not created and replay["job_id"] == view["job_id"]
    changed = {**payload, "model_config": {"temperature": 0.5, "stop": ["different"]}}
    with pytest.raises(IdempotencyMismatch):
        store.submit(payload=changed, **options)


def test_benchmark_shared_and_override_stop_not_returned(client):
    payload = benchmark()
    payload["model_config"]["stop"] = ["shared-private-stop"]
    payload["model_configs"]["ornith_1_5_35b_a3b"]["stop"] = ["override-private-stop"]
    result = client.post("/v1/jobs/benchmarks", headers=auth(), json=payload)
    assert result.status_code == 202
    assert all("stop" not in run["effective_model_config"] for run in result.json()["runs"])
    assert "shared-private-stop" not in result.text
    assert "override-private-stop" not in result.text
    replay = client.post("/v1/jobs/benchmarks", headers=auth(), json=payload)
    assert replay.status_code == 200 and replay.json()["job_id"] == result.json()["job_id"]
    payload["model_config"]["stop"] = ["different"]
    assert client.post("/v1/jobs/benchmarks", headers=auth(), json=payload).status_code == 409
