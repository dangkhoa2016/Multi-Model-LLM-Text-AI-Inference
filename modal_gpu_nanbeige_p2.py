"""Private Nanbeige P2 candidate worker. No public ingress or automatic deploy."""
from __future__ import annotations

import modal

APP_NAME = "multi-model-llm-text-nanbeige-q6k-p2"
WORKER_NAME = "llm_text_nanbeige_gpu_worker"
WEIGHTS_VOLUME = "multi-model-llm-text-nanbeige-q6k-p2-weights"
DB_SECRET_NAME = "multi-model-llm-text-nanbeige-postgresql"
MODEL_ID = "nanbeige4_3_33b"
app = modal.App(APP_NAME)
weights = modal.Volume.from_name(WEIGHTS_VOLUME, create_if_missing=False)
db_secret = modal.Secret.from_name(
    DB_SECRET_NAME,
    required_keys=["LLM_TEXT_DATABASE_URL"],
)
image = (
    modal.Image.from_registry(
        "ghcr.io/ggml-org/llama.cpp@sha256:ae96e52f8b2106ea82bad786ee2d08bb9b0a8c93403df9c27ae1bf065a118089",
        add_python="3.12",
    )
    .dockerfile_commands("ENTRYPOINT []", "CMD []")
    .pip_install(
        "sqlalchemy>=2.0,<3", "psycopg[binary]>=3.2,<4",
        "pydantic>=2.8,<3", "alembic>=1.13,<2",
    )
    .add_local_file(
        "models/nanbeige_q6k.preflight.json",
        "/app/model-profiles/nanbeige_q6k.json",
        copy=True,
    )
    # Runtime-mounted Python source must be the final local-source layer.
    .add_local_python_source("multi_model_llm_text_ai_inference")
)


@app.function(
    name=WORKER_NAME, image=image, secrets=[db_secret],
    volumes={"/weights": weights},
    gpu="L40S", cpu=2.0, memory=8192,
    min_containers=0, timeout=86400, retries=0,
)
def llm_text_nanbeige_gpu_worker(run_id: str, claim_token: str, payload: dict) -> bool:
    """One fenced execution with no retry; private-only GPU."""
    import os

    from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import (
        require_shared_gpu_database_url,
    )
    from multi_model_llm_text_ai_inference.database import (
        make_engine, make_session_factory, verify_schema_revision,
    )
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run
    from multi_model_llm_text_ai_inference.engines.llama_cpp_nanbeige import infer_nanbeige

    url = require_shared_gpu_database_url(os.getenv("LLM_TEXT_DATABASE_URL"))
    engine = make_engine(url, pool_size=1, max_overflow=0)
    try:
        verify_schema_revision(engine)
        store = JobStore(make_session_factory(engine), settings=None)
        return execute_fenced_gpu_run(
            store, run_id, claim_token, payload, infer_nanbeige,
            expected_model_id=MODEL_ID,
        )
    finally:
        engine.dispose()
