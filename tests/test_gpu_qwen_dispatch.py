"""Offline Qwen Strata dispatch regression; no GPU, network, or real provider calls."""
from __future__ import annotations

import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from multi_model_llm_text_ai_inference import database
from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, Job, Run, make_engine, make_session_factory
from multi_model_llm_text_ai_inference.dispatcher import (
    QWEN_GPU_APP_NAME, QWEN_GPU_WORKER_NAME,
    validate_gpu_payload,
)
from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError, execute_fenced_gpu_run
from multi_model_llm_text_ai_inference.jobs import JobStore
from multi_model_llm_text_ai_inference.registry import MODELS

OWNER = "private-qwen-unit-test-token-0123456789012345"
MODEL_ID = "qwen3p8_flash_next"
WORKER_SCRIPT = Path(__file__).resolve().parents[1] / "modal_gpu_qwen.py"


def payload(model=MODEL_ID, max_tokens=160):
    return {
        "request_id": str(uuid4()), "model": model, "purpose": "general_chat",
        "messages": [{"role": "user", "content": "Reply with exactly READY."}],
        "response_format": {"type": "text"},
        "model_config": {"max_output_tokens": max_tokens, "temperature": 0},
    }


@pytest.fixture
def stage(monkeypatch):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(
        gpu_worker_environment="qwen-private",
        mode="modal-gpu-qwen", owner_token=OWNER,
        max_outstanding_jobs_per_client=1, max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5, max_model_runs_per_day_per_client=5,
    )
    store = JobStore(make_session_factory(engine), settings)
    calls = []

    def from_name(app, function, *, environment_name):
        assert (app, function, environment_name) == (
            QWEN_GPU_APP_NAME, QWEN_GPU_WORKER_NAME, settings.gpu_worker_environment,
        )

        def spawn(run_id, token, body):
            calls.append((run_id, token, body))
            return SimpleNamespace(object_id=f"fake-qwen-{len(calls)}")

        return SimpleNamespace(spawn=spawn)

    monkeypatch.setitem(
        sys.modules, "modal",
        SimpleNamespace(Function=SimpleNamespace(from_name=from_name)),
    )
    with TestClient(create_api(settings, store=store)) as client:
        yield client, store, calls
    engine.dispose()


def test_qwen_disabled_by_default():
    assert Settings(owner_token=OWNER).mode == "mock"
    with pytest.raises(ValueError, match="LLM_TEXT_GPU_WORKER_ENVIRONMENT"):
        Settings(owner_token=OWNER, mode="modal-gpu-qwen")
    settings = Settings(
        gpu_worker_environment="qwen-private",
        owner_token=OWNER, mode="modal-gpu-qwen",
        max_outstanding_jobs_per_client=1, max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5, max_model_runs_per_day_per_client=5,
    )
    assert settings.mode == "modal-gpu-qwen"


def test_qwen_fixed_revision_and_quant():
    model = MODELS[MODEL_ID]
    assert model.revision == "f5d175de2cf7f720d45d6064019a81fcf056e986"
    assert model.quantization == "UD-IQ4_XS"
    assert model.public()["gpu_ready"] is False


def test_real_output_mocked_transport_persists_one_completed_run(stage):
    client, store, calls = stage
    body = payload()
    assert validate_gpu_payload(body, model_id=MODEL_ID)
    response = client.post("/v1/jobs/generations", json=body,
                           headers={"Authorization": f"Bearer {OWNER}"})
    assert response.status_code == 202, response.text
    job = response.json()
    assert len(calls) == 1
    run_id, claim, received = calls[0]
    assert store.verify_gpu_claim(run_id, claim, received, expected_model_id=MODEL_ID)
    assert not store.verify_gpu_claim(run_id, claim, received, expected_model_id="nanbeige4_3_33b")
    assert execute_fenced_gpu_run(
        store, run_id, claim, received,
        lambda _: (
            {"type": "text", "model": MODEL_ID, "text": "READY"},
            {"mock": False, "backend": "strata", "gpu": "L40S", "input_tokens": 57,
             "output_tokens": 27},
        ),
        expected_model_id=MODEL_ID,
    )
    response = client.get(f'/v1/jobs/{job["job_id"]}',
                          headers={"Authorization": f"Bearer {OWNER}"})
    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert response.json()["result"]["text"] == "READY"
    assert len(calls) == 1


@pytest.mark.parametrize("model,tokens", [
    ("nanbeige4_3_33b", 160),
    ("ornith_1_5_35b_a3b", 160),
    (MODEL_ID, 0),
])
def test_wrong_model_or_token_limit_is_rejected(stage, model, tokens):
    client, store, calls = stage
    response = client.post("/v1/jobs/generations", json=payload(model,tokens),
                           headers={"Authorization": f"Bearer {OWNER}"})
    assert response.status_code == 422
    assert not calls
    with store.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 0


def test_revision_and_quantization_fence(stage):
    client, store, calls = stage
    response = client.post("/v1/jobs/generations", json=payload(),
                           headers={"Authorization": f"Bearer {OWNER}"})
    assert response.status_code == 202
    run_id, claim, body = calls[0]
    with store.session_factory() as session:
        row = session.get(Run, run_id)
        row.quantization = "Q8_0"
        session.commit()
    assert not store.verify_gpu_claim(run_id, claim, body, expected_model_id=MODEL_ID)


def test_adapter_rejects_wrong_model_before_gpu():
    from multi_model_llm_text_ai_inference.engines.strata_qwen import infer_qwen
    with pytest.raises(GpuStageError, match="GPU_STAGE_PAYLOAD_INVALID"):
        infer_qwen(payload("nanbeige4_3_33b"))


def test_worker_private_and_fixed_source_image():
    worker = WORKER_SCRIPT.read_text()
    assert "create_if_missing=False" in worker
    assert "LLM_TEXT_DATABASE_URL" in worker
    assert 'required_keys=["LLM_TEXT_DATABASE_URL"]' in worker
    assert "LLM_TEXT_GPU_QWEN_EXPECTED_DATABASE" not in worker
    assert "max_containers=1" not in worker and "retries=0" in worker
    assert "98304" in worker
    assert "ghcr.io/niko1221/strata@sha256:" in worker
    assert "@modal.web_endpoint" not in worker


@pytest.mark.parametrize(("url", "error"), [
    (None, "Production requires explicit LLM_TEXT_DATABASE_URL"),
    ("sqlite:///local.sqlite3", "Production requires explicit LLM_TEXT_DATABASE_URL"),
    ("postgresql+psycopg://gpu_worker:test-password@db.invalid/postgres",
     "approved private PostgreSQL database"),
    ("postgresql+psycopg://gpu_worker:test-password@db.invalid/approved_database?sslmode=require", None),
])
@pytest.mark.parametrize("legacy_secret", [False, True])
def test_worker_checks_single_database_url_before_engine(monkeypatch, url, error, legacy_secret):
    if legacy_secret:
        monkeypatch.setenv("LLM_TEXT_DATABASE_SECRET_NAME", "multi-model-llm-text-qwen-postgresql")
    else:
        monkeypatch.delenv("LLM_TEXT_DATABASE_SECRET_NAME", raising=False)
    if url is None:
        monkeypatch.delenv("LLM_TEXT_DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("LLM_TEXT_DATABASE_URL", url)

    def secret(name, *, required_keys):
        assert name == ("multi-model-llm-text-qwen-postgresql" if legacy_secret
                        else "multi-model-llm-text-postgresql")
        assert set(required_keys) == {"LLM_TEXT_DATABASE_URL"}
        return object()

    image = SimpleNamespace()
    image.pip_install = lambda *packages: image
    image.add_local_python_source = lambda package: image
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        App=lambda name: SimpleNamespace(function=lambda **kwargs: lambda worker: worker),
        Volume=SimpleNamespace(from_name=lambda *args, **kwargs: object()),
        Secret=SimpleNamespace(from_name=secret),
        Image=SimpleNamespace(from_registry=lambda *args, **kwargs: image),
    ))
    monkeypatch.setitem(sys.modules, "modal.config", SimpleNamespace(
        config={"environment": "qwen-private"},
    ))
    worker = runpy.run_path(str(WORKER_SCRIPT))[QWEN_GPU_WORKER_NAME]

    class EngineRequested(Exception):
        pass

    def make_test_engine(received_url, **kwargs):
        if error:
            pytest.fail("Worker reached engine creation with invalid database configuration")
        assert received_url == url
        raise EngineRequested

    monkeypatch.setattr(database, "make_engine", make_test_engine)
    if error:
        with pytest.raises(ValueError, match=error) as exc:
            worker("run-id", "claim-token", payload())
        assert "test-password" not in str(exc.value)
    else:
        with pytest.raises(EngineRequested):
            worker("run-id", "claim-token", payload())


@pytest.mark.parametrize("legacy_name", [
    "multi-model-llm-text-qwen-postgresql",
    "multi-model-llm-text-nanbeige-postgresql",
])
def test_worker_database_secret_names_are_explicit_and_fail_closed(monkeypatch, legacy_name):
    from multi_model_llm_text_ai_inference.config import resolve_worker_database_secret_name
    monkeypatch.delenv("LLM_TEXT_DATABASE_SECRET_NAME", raising=False)
    assert resolve_worker_database_secret_name(legacy_name) == "multi-model-llm-text-postgresql"
    monkeypatch.setenv("LLM_TEXT_DATABASE_SECRET_NAME", legacy_name)
    assert resolve_worker_database_secret_name(legacy_name) == legacy_name
    monkeypatch.setenv("LLM_TEXT_DATABASE_SECRET_NAME", "custom-db-secret")
    assert resolve_worker_database_secret_name(legacy_name) == "custom-db-secret"
    for invalid in ("", "invalid/secret", " multi-model-llm-text-postgresql"):
        monkeypatch.setenv("LLM_TEXT_DATABASE_SECRET_NAME", invalid)
        with pytest.raises(ValueError, match="Invalid deployment resource name"):
            resolve_worker_database_secret_name(legacy_name)
