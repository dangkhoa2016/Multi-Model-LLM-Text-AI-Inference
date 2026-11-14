"""Muse Glimmer Q8 candidate: CPU-only metadata and fail-closed checks."""
from __future__ import annotations

from pathlib import Path

import pytest

from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.dispatcher import GPU_MODELS, _GPU_WORKERS
from multi_model_llm_text_ai_inference.engines.llama_cpp_profiles import (
    load_profile, validate_hub_metadata,
)
from multi_model_llm_text_ai_inference.registry import MODELS, resolve_model

ROOT = Path(__file__).resolve().parents[1]
MODEL_ID = "muse_glimmer_30b"
PROFILE = ROOT / "models" / "muse_glimmer_q8.preflight.json"


def test_pinned_q8_metadata_and_exact_upstream_hash():
    profile = load_profile(PROFILE)
    model = MODELS[MODEL_ID]
    assert profile.model_id == MODEL_ID
    assert model.checkpoint == profile.source_repo == "ggml-org/Muse-Glimmer-30B-GGUF"
    assert model.revision == profile.source_revision == "f7904564af4d624372d459825c1eaf23af73677c"
    assert model.quantization == profile.quantization == "Q8_0"
    assert profile.filename == "Muse-Glimmer-30B-Q8_0.gguf"
    assert profile.expected_bytes == 29612961088
    assert profile.expected_sha256 == "2c280b3334b8d980412cf26e1ef62b65cea293e99cce1a8d8b934aa17c2c0bce"
    assert profile.source_license == "apache-2.0"
    assert not profile.gpu_ready

    metadata = {
        "sha": profile.source_revision, "private": False, "gated": False,
        "cardData": {"license": "apache-2.0"},
        "siblings": [{"rfilename": profile.filename,
                      "size": profile.expected_bytes,
                      "lfs": {"sha256": profile.expected_sha256}}],
    }
    validate_hub_metadata(profile, metadata)
    metadata["siblings"][0]["lfs"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="HUB_ARTIFACT_SHA256_MISMATCH"):
        validate_hub_metadata(profile, metadata)


def test_muse_requires_separate_explicit_gpu_mode_and_stays_disabled():
    assert GPU_MODELS["modal-gpu-muse"] == MODEL_ID
    assert _GPU_WORKERS["modal-gpu-muse"] == (
        "multi-model-llm-text-muse-q8-p2", "llm_text_muse_gpu_worker",
    )
    assert MODELS[MODEL_ID].optional is True
    with pytest.raises(KeyError, match="disabled"):
        resolve_model(MODEL_ID)
    with pytest.raises(ValueError, match="LLM_TEXT_GPU_WORKER_ENVIRONMENT"):
        Settings(mode="modal-gpu-muse",owner_token="private-muse-test-owner-token-0123456789012345")
    settings=Settings(
        mode="modal-gpu-muse",owner_token="private-muse-test-owner-token-0123456789012345",
        gpu_worker_environment="multi-model-llm-text-ai-inference-gpu-muse-q8-staging",
        max_outstanding_jobs_per_client=1,max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5,max_model_runs_per_day_per_client=5,
    )
    assert settings.mode=="modal-gpu-muse"


def test_private_muse_worker_reuses_shared_db_and_existing_fencing():
    worker = (ROOT / "modal_gpu_muse_p2.py").read_text(encoding="utf-8")
    adapter = (ROOT / "src/multi_model_llm_text_ai_inference/engines/llama_cpp_muse.py").read_text(encoding="utf-8")
    assert 'required_keys=["LLM_TEXT_DATABASE_URL"]' in worker
    assert 'create_if_missing=False' in worker
    assert 'gpu="L40S"' in worker
    assert 'max_containers=1' not in worker and 'retries=0' in worker
    assert 'execute_fenced_gpu_run' in worker
    assert 'expected_model_id=MODEL_ID' in worker
    assert '@modal.web_endpoint' not in worker
    assert 'verify_local_weights(profile, WEIGHTS_PATH)' in adapter
    assert 'build_llama_server_command(' in adapter
    assert '"mock": False' in adapter
    assert '"--jinja"' in adapter
    assert "enable_thinking" not in adapter


def test_muse_gpu_mode_obeys_global_daily_reservations():
    """Muse admission does not enforce a legacy daily reservation quota."""
    from multi_model_llm_text_ai_inference.database import Base, make_engine, make_session_factory
    from multi_model_llm_text_ai_inference.jobs import JobStore

    engine = make_engine("sqlite+pysqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        settings = Settings(
            mode="modal-gpu-muse",
            owner_token="private-muse-test-owner-token-0123456789012345",
            gpu_worker_environment="multi-model-llm-text-ai-inference-gpu-muse-q8-staging",
            max_outstanding_jobs_per_client=1, max_pending_runs_per_model=1,
            max_jobs_per_day_per_client=5, max_model_runs_per_day_per_client=5,
            max_gpu_global_daily_reservations=1,
        )
        store = JobStore(make_session_factory(engine), settings)
        with store.session_factory() as session:
            store._admit(session, "muse_first", [MODEL_ID])
            session.commit()
        with store.session_factory() as session:
            store._admit(session, "muse_second", [MODEL_ID])
            session.commit()
    finally:
        engine.dispose()
