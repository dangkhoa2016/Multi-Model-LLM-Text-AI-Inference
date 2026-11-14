"""Muse Q8 fenced inference does not consume legacy shared quota windows."""
from __future__ import annotations

from uuid import uuid4

from sqlalchemy import select

from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import (
    Base, UsageWindow, make_engine, make_session_factory,
)
from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run
from multi_model_llm_text_ai_inference.jobs import (
    GPU_GLOBAL_QUOTA_CLIENT, GPU_GLOBAL_RESERVATION_SCOPE, JobStore,
)
from multi_model_llm_text_ai_inference.schemas import GenerationRequest

MODEL_ID = "muse_glimmer_30b"


def _payload():
    return GenerationRequest.model_validate({
        "request_id": str(uuid4()),
        "model": MODEL_ID,
        "messages": [{"role": "user", "content": "Synthetic CPU-only no-quota fixture"}],
        "model_config": {"temperature": 0, "max_output_tokens": 8},
    }).model_dump(mode="json", by_alias=True)


def test_muse_private_gpu_mode_avoids_legacy_reservation_and_marks_nonmock():
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(
        owner_token="private-muse-test-owner-token-0123456789012345",
        mode="modal-gpu-muse",
        gpu_worker_environment="multi-model-llm-text-ai-inference-gpu-muse-q8-staging",
        max_outstanding_jobs_per_client=1,
        max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5,
        max_model_runs_per_day_per_client=5,
        max_gpu_global_daily_reservations=1,
    )
    store = JobStore(make_session_factory(engine), settings)
    try:
        body = _payload()
        job, created = store.submit(
            client_id="owner", request_id=body["request_id"],
            idempotency_key="muse-gpu-" + body["request_id"],
            payload=body, models=[MODEL_ID], kind="generation",
        )
        assert created and job["mock"] is False
        run_id = job["runs"][0]["run_id"]
        claim = store.claim_run(run_id, expected_job_id=job["job_id"])
        assert claim
        assert execute_fenced_gpu_run(
            store, run_id, claim, body,
            lambda _: (
                {"type": "text", "text": "READY", "model": MODEL_ID},
                {"mock": False, "input_tokens": 5, "output_tokens": 2},
            ),
            expected_model_id=MODEL_ID,
        )
        assert store.get("owner", job["job_id"])["status"] == "completed"
        with store.session_factory() as session:
            reservation = session.scalar(select(UsageWindow).where(
                UsageWindow.client_id == GPU_GLOBAL_QUOTA_CLIENT,
                UsageWindow.scope == GPU_GLOBAL_RESERVATION_SCOPE,
            ))
            assert reservation is None
        other = _payload()
        next_job, created = store.submit(
            client_id="owner", request_id=other["request_id"],
            idempotency_key="muse-gpu-" + other["request_id"],
            payload=other, models=[MODEL_ID], kind="generation",
        )
        assert created and next_job["job_id"] != job["job_id"]
    finally:
        engine.dispose()
