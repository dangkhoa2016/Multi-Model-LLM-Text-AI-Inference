"""CPU-only Q8 regression: pinned artifacts, routing, fencing and read-only recovery."""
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
    ("ornith_1_5_35b_a3b","modal-gpu-ornith-q8","ornith_q8.preflight.json",
     "Ornith-1.5-35B-Q8_0.gguf",37802149280,
     "de46c4baf4b4dd85ea438bb0f757f21c38841a353506579979bba114311658c3",
     "multi-model-llm-text-ornith","llm_text_ornith_gpu_worker"),
    ("nanbeige4_3_33b","modal-gpu-nanbeige-q8","nanbeige_q8.preflight.json",
     "Nanbeige4.3-33B-q8_0.gguf",35195128544,
     "1f1961698180c0ff68d89d1ba057204538af5f6f4a0ac937c4ea5ec77a4f8472",
     "multi-model-llm-text-nanbeige","llm_text_nanbeige_gpu_worker"),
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
    assert not profile.gpu_ready and not registry.optional
    assert resolve_model(model).model_id == model
    assert resolve_model(model,allowed_optional_id=model).model_id==model
    assert GPU_MODELS[mode]==model
    assert _GPU_WORKERS[mode]==(app,worker)
    assert validate_gpu_payload(payload(model),model_id=model)
    assert not validate_gpu_payload(payload("muse_glimmer_30b"),model_id=model)
    worker_source=(ROOT/("modal_gpu_ornith.py" if "ornith" in mode else "modal_gpu_nanbeige.py")).read_text()
    assert 'create_if_missing=False' in worker_source
    assert 'gpu=gpu_type(' in worker_source
    assert 'retries=0' in worker_source
    if model == "nanbeige4_3_33b":
        assert 'container_limits("NANBEIGE")' in worker_source
        assert 'model_id=MODEL_ID' in worker_source and 'container.worker.run(' in worker_source
    else:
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

def test_registry_has_exactly_four_canonical_models():
    assert set(MODELS) == {"qwen3p8_flash_next", "ornith_1_5_35b_a3b", "nanbeige4_3_33b", "muse_glimmer_30b"}
    assert MODELS["ornith_1_5_35b_a3b"].quantization=="Q8_0"
    assert MODELS["nanbeige4_3_33b"].quantization=="Q8_0"
    assert GPU_MODELS["modal-gpu-ornith"]=="ornith_1_5_35b_a3b"
    assert GPU_MODELS["modal-gpu-nanbeige"]=="nanbeige4_3_33b"


@pytest.mark.parametrize("family,model_id", [
    ("ornith", "ornith_1_5_35b_a3b"),
    ("nanbeige", "nanbeige4_3_33b"),
])
@pytest.mark.parametrize("mismatch,status", [
    ("quantization", "completed"), ("worker_app", "running"),
    ("model_id", "queued"), ("worker_function", "execution_uncertain"),
])
def test_unrecognized_routes_remain_read_only(family, model_id, mismatch, status):
    from datetime import datetime, timedelta, timezone
    from multi_model_llm_text_ai_inference.database import Run, Job
    engine = make_engine("sqlite+pysqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        settings = Settings(mode="modal", owner_token=OWNER,
                            enabled_models=(model_id,),
                            gpu_worker_environment="existing-private-environment")
        store = JobStore(make_session_factory(engine), settings)
        data = payload(model_id)
        job, _ = store.submit(client_id="owner", request_id=data["request_id"],
                              idempotency_key=data["request_id"], payload=data,
                              models=[model_id], kind="generation")
        run_id = job["runs"][0]["run_id"]
        claim = store.claim_run(run_id, expected_job_id=job["job_id"])
        assert claim
        mismatches = {"quantization": "UD-IQ4_XS", "worker_app": "unrecognized-worker",
                      "model_id": model_id + "_retired", "worker_function": "unrecognized-function"}
        with store.session_factory() as session:
            row = session.get(Run, run_id)
            row.status = status
            setattr(row, mismatch, mismatches[mismatch])
            row.started_at = datetime.now(timezone.utc) - timedelta(hours=3)
            if status == "completed":
                row.result_json = '{"type":"text","text":"READY"}'
                row.metrics_json = '{"mock":false}'
            session.get(Job, job["job_id"]).status = status
            session.commit()
        assert store.route_for_run(run_id) is None
        assert not store.verify_gpu_claim(run_id, claim, data, expected_model_id=model_id)
        assert not store.finish_run(run_id, claim, {"type":"text","text":"new"}, {"mock":False})
        assert store.reconcile_stale(apply=True) == 0
        view = store.get("owner", job["job_id"])
        assert view == store.by_request("owner", data["request_id"])
        assert store.get("other", job["job_id"]) is None
        assert store.by_request("other", data["request_id"]) is None
        assert view["runs"][0]["status"] == status
        assert view["runs"][0]["quantization"] == (mismatches[mismatch] if mismatch == "quantization" else "Q8_0")
        assert view["runs"][0]["mock"] is None
        if status == "completed":
            assert view["result"]["text"] == "READY"
            assert view["metrics"]["mock"] is False
    finally:
        engine.dispose()


def test_canonical_gpu_deployment_images_include_native_transport_dependency():
    import ast
    for filename in ("modal_gpu_nanbeige.py", "modal_gpu_ornith.py",
                     "modal_gpu_muse.py", "modal_gpu_qwen.py"):
        tree = ast.parse((ROOT / filename).read_text())
        packages = [arg.value for node in ast.walk(tree) if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute) and node.func.attr == "pip_install"
                    for arg in node.args if isinstance(arg, ast.Constant)
                    and isinstance(arg.value, str)]
        assert any(p.startswith("httpx>=") for p in packages), filename
