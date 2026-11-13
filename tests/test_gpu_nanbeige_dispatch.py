"""CPU-only tests of the private Nanbeige path; no real GPU or Modal calls."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import (
    Base, Job, Run, make_engine, make_session_factory,
)
from multi_model_llm_text_ai_inference.dispatcher import (
    GPU_APP_NAME, GPU_WORKER_NAME,
    NANBEIGE_GPU_APP_NAME, NANBEIGE_GPU_WORKER_NAME,
    validate_gpu_payload,
)
from multi_model_llm_text_ai_inference.gpu_stage import (
    GpuStageError, execute_fenced_gpu_run,
)
from multi_model_llm_text_ai_inference.jobs import JobStore
from multi_model_llm_text_ai_inference.registry import MODELS

OWNER = "private-nanbeige-test-token-example-01234567890123456789"
MODEL_ID = "nanbeige4_3_33b"
ROOT = Path(__file__).resolve().parents[1]


def payload(model: str = MODEL_ID, tokens: int = 160) -> dict:
    return {
        "request_id": str(uuid4()),
        "model": model,
        "purpose": "general_chat",
        "messages": [{"role": "user", "content": "Synthetic CPU-only prompt"}],
        "response_format": {"type": "text"},
        "model_config": {"max_output_tokens": tokens, "temperature": 0},
    }


def headers() -> dict:
    return {"Authorization": f"Bearer {OWNER}"}


@pytest.fixture
def stage(monkeypatch):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(
        gpu_worker_environment="nanbeige-private",
        mode="modal-gpu-nanbeige", gpu_nanbeige_enabled=True,
        owner_token=OWNER, max_outstanding_jobs_per_client=1,
        max_pending_runs_per_model=1, max_jobs_per_day_per_client=5,
        max_model_runs_per_day_per_client=5,
    )
    store = JobStore(make_session_factory(engine), settings)
    calls = []

    def from_name(app, function, *, environment_name):
        assert (app, function, environment_name) == (
            NANBEIGE_GPU_APP_NAME, NANBEIGE_GPU_WORKER_NAME,
            settings.gpu_worker_environment,
        )

        def spawn(run_id, token, original):
            calls.append((run_id, token, original))
            return SimpleNamespace(object_id=f"fake-nanbeige-{len(calls)}")

        return SimpleNamespace(spawn=spawn)

    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        Function=SimpleNamespace(from_name=from_name),
    ))
    with TestClient(create_api(settings, store=store)) as client:
        yield client, store, calls
    engine.dispose()


def test_nanbeige_never_automatically_enabled():
    assert Settings(owner_token=OWNER).mode == "mock"
    with pytest.raises(ValueError, match="NANBEIGE_ENABLED"):
        Settings(owner_token=OWNER, mode="modal-gpu-nanbeige")
    with pytest.raises(ValueError, match="GPU opt-in must be boolean"):
        Settings(owner_token=OWNER, gpu_nanbeige_enabled="true")
    with pytest.raises(ValueError, match="LLM_TEXT_GPU_WORKER_ENVIRONMENT"):
        Settings(owner_token=OWNER, mode="modal-gpu-nanbeige", gpu_nanbeige_enabled=True)
    assert (GPU_APP_NAME, GPU_WORKER_NAME) != (NANBEIGE_GPU_APP_NAME, NANBEIGE_GPU_WORKER_NAME)


def test_nanbeige_stub_end_to_end_stores_result_and_cost_neutral_metrics(stage):
    client, store, calls = stage
    request_body = payload()
    assert validate_gpu_payload(request_body, model_id=MODEL_ID)
    response = client.post("/v1/jobs/generations", headers=headers(), json=request_body)
    assert response.status_code == 202, response.text
    created = response.json()
    assert created["mock"] is False
    assert created["runs"][0]["model_revision"] == MODELS[MODEL_ID].revision
    assert len(calls) == 1
    run_id, claim, original = calls[0]

    assert store.verify_gpu_claim(
        run_id, claim, original, expected_model_id=MODEL_ID,
    )
    assert not store.verify_gpu_claim(run_id, claim, original)
    assert not store.verify_gpu_claim(
        run_id, "incorrect", original, expected_model_id=MODEL_ID,
    )
    assert execute_fenced_gpu_run(
        store, run_id, claim, original,
        lambda _: (
            {"type": "text", "model": MODEL_ID, "text": "READY"},
            {"mock": False, "input_tokens": 19, "output_tokens": 67},
        ),
        expected_model_id=MODEL_ID,
    )
    assert not execute_fenced_gpu_run(
        store, run_id, claim, original,
        lambda _: pytest.fail("An accepted attempt must not replay"),
        expected_model_id=MODEL_ID,
    )
    found = client.get(f'/v1/jobs/{created["job_id"]}', headers=headers())
    assert found.status_code == 200
    assert found.json()["status"] == "completed"
    assert found.json()["result"]["text"] == "READY"
    assert client.post("/v1/jobs/generations", headers=headers(),
                       json=request_body).status_code == 200
    assert len(calls) == 1
    metrics = client.get("/v1/ops/metrics", headers=headers()).json()
    assert metrics["gpu_admission_quota"] == "unlimited"


@pytest.mark.parametrize("model,tokens", [
    ("ornith_1_5_35b_a3b", 160),
    ("qwen3p8_flash_next", 160),
    (MODEL_ID, 0),
])
def test_wrong_model_and_token_limit_fail_before_db_or_modal(stage, model, tokens):
    client, store, calls = stage
    invalid = payload(model=model, tokens=tokens)
    assert not validate_gpu_payload(invalid, model_id=MODEL_ID)
    result = client.post("/v1/jobs/generations", headers=headers(), json=invalid)
    assert result.status_code == 422
    assert not calls
    with store.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 0


def test_revision_drift_blocks_run_even_with_valid_claim(stage):
    client, store, calls = stage
    result = client.post("/v1/jobs/generations",
                         headers=headers(), json=payload())
    assert result.status_code == 202
    run_id, claim, original = calls[0]
    with store.session_factory() as session:
        row = session.get(Run, run_id)
        row.model_revision = "untrusted-drift"
        session.commit()
    assert not store.verify_gpu_claim(
        run_id, claim, original, expected_model_id=MODEL_ID,
    )
    assert not execute_fenced_gpu_run(
        store, run_id, claim, original,
        lambda _: pytest.fail("A tampered revision cannot execute"),
        expected_model_id=MODEL_ID,
    )


def test_unknown_worker_outcome_stays_uncertain_and_blocks_retry(stage):
    client, store, calls = stage
    result = client.post("/v1/jobs/generations",
                         headers=headers(), json=payload())
    run_id, claim, original = calls[0]

    def unknown(_):
        raise RuntimeError("Untrusted provider traceback must not be persisted")

    assert not execute_fenced_gpu_run(
        store, run_id, claim, original, unknown,
        expected_model_id=MODEL_ID,
    )
    status = store.get("owner", result.json()["job_id"])
    assert status["status"] == "execution_uncertain"
    assert status["runs"][0]["error_code"] == "GPU_EXECUTION_OUTCOME_UNKNOWN"
    assert "Untrusted provider" not in str(status)
    assert client.post(
        f'/v1/jobs/{result.json()["job_id"]}/runs/{run_id}/retry',
        headers=headers(),
    ).status_code == 409
    assert len(calls) == 1


def test_multi_model_gpu_benchmark_is_not_admitted(stage):
    client, store, calls = stage
    response = client.post("/v1/jobs/benchmarks", headers=headers(), json={
        "request_id": str(uuid4()),
        "purpose": "comparison",
        "models": [MODEL_ID, "ornith_1_5_35b_a3b"],
        "messages": [{"role": "user", "content": "synthetic"}],
        "opt_in": True, "max_gpu_seconds": 120,
    })
    assert response.status_code == 422
    assert not calls
    assert validate_gpu_payload(payload(model="ornith_1_5_35b_a3b"))
    assert not validate_gpu_payload(payload())


def test_adapter_fails_closed_if_model_or_weights_invalid(monkeypatch):
    from multi_model_llm_text_ai_inference.engines import llama_cpp_nanbeige
    with pytest.raises(GpuStageError, match="GPU_STAGE_PAYLOAD_INVALID"):
        llama_cpp_nanbeige.infer_nanbeige(payload("ornith_1_5_35b_a3b"))
    monkeypatch.setattr(
        llama_cpp_nanbeige, "PROFILE_PATH",
        ROOT / "models" / "nanbeige_q6k.preflight.json",
    )
    with pytest.raises(GpuStageError, match="GPU_STAGE_WEIGHTS_VERIFY"):
        llama_cpp_nanbeige.infer_nanbeige(payload())


def test_worker_isolated_and_has_no_public_http_decorator():
    worker = (ROOT / "modal_gpu_nanbeige_p2.py").read_text(encoding="utf-8")
    assert "create_if_missing=False" in worker
    assert 'required_keys=["LLM_TEXT_DATABASE_URL"]' in worker
    assert "LLM_TEXT_GPU_NANBEIGE_EXPECTED_DATABASE" not in worker
    assert "expected_model_id=MODEL_ID" in worker
    assert "retries=0" in worker
    assert "max_containers=1" not in worker
    # Modal cannot perform a copied build-layer step after a mounted source.
    assert worker.index(".add_local_file(") < worker.index(".add_local_python_source(")
    assert "@modal.web_endpoint" not in worker
    assert "require_shared_gpu_database_url" in worker
