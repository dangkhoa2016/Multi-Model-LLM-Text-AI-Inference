"""Private Qwen Strata GPU worker, using the approved inference database."""
from __future__ import annotations

import os
import modal
from multi_model_llm_text_ai_inference.autoscaling import container_limits, cpu_count, gpu_type, positive_int
from modal.config import config as modal_config
from multi_model_llm_text_ai_inference.config import resource_name, worker_environment

from multi_model_llm_text_ai_inference.config import resolve_worker_database_secret_name

APP_NAME = resource_name("QWEN_APP_NAME", "multi-model-llm-text-qwen")
WORKER_NAME = "llm_text_qwen_gpu_worker"
MODEL_ID = "qwen3p8_flash_next"
WEIGHTS_VOLUME = resource_name("QWEN_WEIGHTS_VOLUME", "multi-model-llm-text-qwen-weights")
DB_SECRET_NAME = resolve_worker_database_secret_name("multi-model-llm-text-qwen-postgresql")
STRATA_IMAGE = (
    "ghcr.io/niko1221/strata@sha256:"
    "395a27a39c59bd3310a2caf659f83f550947be826c18f2d031b1606bbad3d489"
)

app = modal.App(APP_NAME)
weights = modal.Volume.from_name(WEIGHTS_VOLUME, create_if_missing=False)
db_secret = modal.Secret.from_name(
    DB_SECRET_NAME,
    required_keys=["LLM_TEXT_DATABASE_URL"],
)
image = (
    modal.Image.from_registry(STRATA_IMAGE, add_python="3.12")
    .pip_install(
        "sqlalchemy>=2.0,<3", "psycopg[binary]>=3.2,<4",
        "pydantic>=2.8,<3", "alembic>=1.13,<2", "httpx>=0.27,<1",
    )
    # Add the project only after all image-building operations.
    .add_local_python_source("multi_model_llm_text_ai_inference")
)


@app.function(
    env=worker_environment("QWEN", modal_config.get("environment") or ""),
    name=WORKER_NAME, image=image, secrets=[db_secret],
    volumes={"/weights": weights}, gpu=gpu_type("QWEN"), cpu=cpu_count("QWEN", 8),
    memory=positive_int("QWEN", "MEMORY_MIB", 98304, 1048576),
    timeout=positive_int("QWEN", "TIMEOUT_SECONDS", 86400, 86400), startup_timeout=positive_int("QWEN", "STARTUP_TIMEOUT_SECONDS", 1200, 3600), retries=0, scaledown_window=positive_int("QWEN", "SCALEDOWN_SECONDS", 60, 1200),
    **container_limits("QWEN"),
)
def llm_text_qwen_gpu_worker(run_id: str, claim_token: str, payload: dict) -> bool:
    """One fenced run; no public ingress, retries, schema writes or new DB."""
    from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import (
        require_shared_gpu_database_url,
    )
    from multi_model_llm_text_ai_inference.database import (
        make_engine, make_session_factory, verify_schema_revision,
    )
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run_hosted
    from multi_model_llm_text_ai_inference.engines.strata_qwen import infer_qwen

    # Require the approved database identity before creating an engine.
    url = require_shared_gpu_database_url(os.getenv("LLM_TEXT_DATABASE_URL"))
    engine = make_engine(url, pool_size=1, max_overflow=0)
    try:
        verify_schema_revision(engine)
        store = JobStore(make_session_factory(engine), settings=None)
        return execute_fenced_gpu_run_hosted(
            store, run_id, claim_token, payload, infer_qwen,
            expected_model_id=MODEL_ID,
            expected_worker_app=APP_NAME,
            expected_worker_function=WORKER_NAME,
            expected_worker_environment=os.getenv("LLM_TEXT_WORKER_ENVIRONMENT"),
        )
    finally:
        engine.dispose()
