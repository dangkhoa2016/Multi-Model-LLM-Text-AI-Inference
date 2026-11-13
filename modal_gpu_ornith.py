"""Private Ornith Q8_0 worker with a persistent runtime."""
from __future__ import annotations
import os
import modal
from multi_model_llm_text_ai_inference.autoscaling import container_limits, cpu_count, gpu_type, positive_int
from modal.config import config as modal_config
from multi_model_llm_text_ai_inference.config import resource_name, worker_environment

APP_NAME = resource_name("ORNITH_APP_NAME", "multi-model-llm-text-ornith")
WORKER_NAME = "llm_text_ornith_gpu_worker"
MODEL_ID = "ornith_1_5_35b_a3b"

app = modal.App(APP_NAME)
weights = modal.Volume.from_name(
    resource_name("ORNITH_WEIGHTS_VOLUME", "multi-model-llm-text-ornith-weights"), create_if_missing=False)
db_secret = modal.Secret.from_name(
    resource_name("DATABASE_SECRET_NAME", "multi-model-llm-text-postgresql"), required_keys=["LLM_TEXT_DATABASE_URL"]
)
image = (
    modal.Image.from_registry(
        "ghcr.io/ggml-org/llama.cpp@sha256:ae96e52f8b2106ea82bad786ee2d08bb9b0a8c93403df9c27ae1bf065a118089",
        add_python="3.12",
    )
    .dockerfile_commands("ENTRYPOINT []", "CMD []")
    .pip_install("sqlalchemy>=2.0,<3", "psycopg[binary]>=3.2,<4", "pydantic>=2.8,<3", "alembic>=1.13,<2", "httpx>=0.27,<1")
    .add_local_file("models/ornith_q8.preflight.json", "/app/model-profiles/ornith_q8.json", copy=True)
    .add_local_python_source("multi_model_llm_text_ai_inference")
)

@app.function(
    env=worker_environment("ORNITH", modal_config.get("environment") or ""),
    name=WORKER_NAME, image=image, secrets=[db_secret], volumes={"/weights":weights},
    gpu=gpu_type("ORNITH"), cpu=cpu_count("ORNITH", 2), memory=positive_int("ORNITH", "MEMORY_MIB", 8192, 1048576),  timeout=positive_int("ORNITH", "TIMEOUT_SECONDS", 86400, 86400), retries=0,
    **container_limits("ORNITH"),
)
def llm_text_ornith_gpu_worker(run_id: str, claim_token: str, payload: dict) -> bool:
    from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import require_shared_gpu_database_url
    from multi_model_llm_text_ai_inference.database import make_engine, make_session_factory, verify_schema_revision
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run_hosted
    from multi_model_llm_text_ai_inference.engines.llama_cpp_q8 import infer_ornith_persistent

    url = require_shared_gpu_database_url(os.getenv("LLM_TEXT_DATABASE_URL"))
    engine = make_engine(url, pool_size=1, max_overflow=0)
    try:
        verify_schema_revision(engine)
        store = JobStore(make_session_factory(engine), settings=None)
        return execute_fenced_gpu_run_hosted(
            store, run_id, claim_token, payload,
            infer_ornith_persistent,
            expected_model_id=MODEL_ID,
            expected_worker_app=APP_NAME,
            expected_worker_function=WORKER_NAME,
            expected_worker_environment=os.getenv("LLM_TEXT_WORKER_ENVIRONMENT"),
        )
    finally:
        engine.dispose()
