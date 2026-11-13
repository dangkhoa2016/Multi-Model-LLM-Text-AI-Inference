"""CPU-only Q8 candidate regression: source pins, opt-in, quotas, fencing and Q6 coexistence."""
from __future__ import annotations
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select

from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, UsageWindow, make_engine, make_session_factory
from multi_model_llm_text_ai_inference.dispatcher import GPU_MODELS, _GPU_WORKERS, validate_gpu_payload
from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run
from multi_model_llm_text_ai_inference.jobs import JobStore, GPU_GLOBAL_QUOTA_CLIENT, GPU_GLOBAL_RESERVATION_SCOPE
from multi_model_llm_text_ai_inference.registry import MODELS, resolve_model
from multi_model_llm_text_ai_inference.schemas import GenerationRequest
from multi_model_llm_text_ai_inference.engines.llama_cpp_profiles import load_profile

ROOT=Path(__file__).resolve().parents[1]
OWNER="private-q8-tests-owner-token-0123456789012345"
CASES=[
    ("ornith_1_5_35b_a3b_q8","modal-gpu-ornith-q8","ornith_q8.preflight.json",
     "Ornith-1.5-35B-Q8_0.gguf",37802149280,
     "de46c4baf4b4dd85ea438bb0f757f21c38841a353506579979bba114311658c3",
     "multi-model-llm-text-ornith-q8-p2","llm_text_ornith_q8_gpu_worker"),
    ("nanbeige4_3_33b_q8","modal-gpu-nanbeige-q8","nanbeige_q8.preflight.json",
     "Nanbeige4.3-33B-q8_0.gguf",35195128544,
     "1f1961698180c0ff68d89d1ba057204538af5f6f4a0ac937c4ea5ec77a4f8472",
     "multi-model-llm-text-nanbeige-q8-p2","llm_text_nanbeige_q8_gpu_worker"),
]

def payload(model_id):
    return GenerationRequest.model_validate({
        "request_id":str(uuid4()),"model":model_id,
        "messages":[{"role":"user","content":"Reply with exactly READY."}],
        "model_config":{"max_output_tokens":160,"temperature":0}
    }).model_dump(mode="json",by_alias=True)

@pytest.mark.parametrize("model,mode,profile_file,filename,size,checksum,app,worker",CASES)
def test_q8_pinned_and_private(model,mode,profile_file,filename,size,checksum,app,worker):
    profile=load_profile(ROOT/"models"/profile_file)
    registry=MODELS[model]
    assert profile.model_id==model
    assert profile.source_repo==registry.checkpoint
    assert profile.source_revision==registry.revision
    assert profile.quantization==registry.quantization=="Q8_0"
    assert profile.filename==filename
    assert profile.expected_bytes==size
    assert profile.expected_sha256==checksum
    assert not profile.gpu_ready and registry.optional
    with pytest.raises(KeyError):
        resolve_model(model)
    assert resolve_model(model,allowed_optional_id=model).model_id==model
    assert GPU_MODELS[mode]==model
    assert _GPU_WORKERS[mode]==(app,worker)
    assert validate_gpu_payload(payload(model),model_id=model)
    assert not validate_gpu_payload(payload("muse_glimmer_30b"),model_id=model)
    worker_source=(ROOT/("modal_gpu_ornith_q8_p2.py" if "ornith" in mode else "modal_gpu_nanbeige_q8_p2.py")).read_text()
    assert 'create_if_missing=False' in worker_source
    assert 'gpu="L40S"' in worker_source
    assert 'max_containers=1' not in worker_source and 'retries=0' in worker_source
    assert 'execute_fenced_gpu_run' in worker_source
    assert 'expected_model_id=MODEL_ID' in worker_source
    assert '@modal.web_endpoint' not in worker_source

@pytest.mark.parametrize("case",CASES)
def test_q8_single_gpu_fenced_and_shared_quota(case):
    model, mode, *_ = case
    engine=make_engine("sqlite+pysqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        settings=Settings(
            mode=mode,owner_token=OWNER,gpu_worker_environment="existing-private-environment",
            max_outstanding_jobs_per_client=1,max_pending_runs_per_model=1,
            max_jobs_per_day_per_client=5,max_model_runs_per_day_per_client=5,
            max_gpu_global_daily_reservations=1,
        )
        store=JobStore(make_session_factory(engine),settings)
        data=payload(model)
        job,created=store.submit(
            client_id="owner",request_id=data["request_id"],
            idempotency_key=data["request_id"],payload=data,
            models=[model],kind="generation",
        )
        assert created and job["mock"] is False
        run_id=job["runs"][0]["run_id"]
        claim=store.claim_run(run_id,expected_job_id=job["job_id"])
        assert claim
        assert not store.verify_gpu_claim(run_id,claim,payload("muse_glimmer_30b"),expected_model_id=model)
        assert store.verify_gpu_claim(run_id,claim,data,expected_model_id=model)
        assert execute_fenced_gpu_run(
            store,run_id,claim,data,
            lambda _:({"type":"text","text":"READY","model":model},
                      {"mock":False,"input_tokens":10,"output_tokens":2}),
            expected_model_id=model,
        )
        with store.session_factory() as session:
            used=session.scalar(select(UsageWindow).where(
                UsageWindow.client_id==GPU_GLOBAL_QUOTA_CLIENT,
                UsageWindow.scope==GPU_GLOBAL_RESERVATION_SCOPE
            ))
            assert used is None
        second=payload(model)
        next_job,created=store.submit(client_id="owner",request_id=second["request_id"],
            idempotency_key=second["request_id"],payload=second,
            models=[model],kind="generation")
        assert created and next_job["job_id"]!=job["job_id"]
    finally:
        engine.dispose()

def test_original_q6_models_untouched():
    assert MODELS["ornith_1_5_35b_a3b"].quantization=="Q6_K"
    assert MODELS["nanbeige4_3_33b"].quantization=="Q6_K"
    assert GPU_MODELS["modal-gpu-ornith"]=="ornith_1_5_35b_a3b"
    assert GPU_MODELS["modal-gpu-nanbeige"]=="nanbeige4_3_33b"
