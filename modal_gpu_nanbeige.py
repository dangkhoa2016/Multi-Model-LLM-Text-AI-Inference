"""Private Nanbeige Q8_0 worker with one resident runtime per warm container."""
from __future__ import annotations

import asyncio
import atexit
import os

import modal
from multi_model_llm_text_ai_inference.autoscaling import container_limits, cpu_count, gpu_type, positive_int
from modal.config import config as modal_config
from multi_model_llm_text_ai_inference.config import resource_name, worker_environment

from multi_model_llm_text_ai_inference.config import resolve_worker_database_secret_name

APP_NAME = resource_name("NANBEIGE_APP_NAME", "multi-model-llm-text-nanbeige")
WORKER_NAME = "llm_text_nanbeige_gpu_worker"
MODEL_ID = "nanbeige4_3_33b"

app = modal.App(APP_NAME)
weights = modal.Volume.from_name(
    resource_name("NANBEIGE_WEIGHTS_VOLUME", "multi-model-llm-text-nanbeige-weights"), create_if_missing=False,
).with_mount_options(read_only=True)
db_secret = modal.Secret.from_name(
    resolve_worker_database_secret_name("multi-model-llm-text-nanbeige-postgresql"),
    required_keys=["LLM_TEXT_DATABASE_URL"],
)
image = (
    modal.Image.from_registry(
        "ghcr.io/ggml-org/llama.cpp@sha256:ae96e52f8b2106ea82bad786ee2d08bb9b0a8c93403df9c27ae1bf065a118089",
        add_python="3.12",
    )
    .dockerfile_commands("ENTRYPOINT []", "CMD []")
    .pip_install("sqlalchemy>=2.0,<3", "psycopg[binary]>=3.2,<4", "pydantic>=2.8,<3",
                 "alembic>=1.13,<2", "httpx>=0.27,<1", "cryptography>=44,<50")
    .add_local_file("models/nanbeige_q8.preflight.json", "/app/model-profiles/nanbeige_q8.json", copy=True)
    .add_local_python_source(
        "multi_model_llm_text_ai_inference",
        ignore=lambda path: path.suffix not in {".py", ".gbnf"},
    )
)


class ContainerWorker:
    def __init__(self) -> None:
        from multi_model_llm_text_ai_inference.database import (
            make_engine, make_session_factory, verify_schema_revision,
        )
        from multi_model_llm_text_ai_inference.engines.llama_cpp import _observed_vram
        from multi_model_llm_text_ai_inference.engines.llama_cpp_q8 import nanbeige_runtime
        from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import require_shared_gpu_database_url
        from multi_model_llm_text_ai_inference.jobs import JobStore
        from multi_model_llm_text_ai_inference.live_relay import PostgresLiveRelay
        from multi_model_llm_text_ai_inference.native_worker import NativeWorker

        url = require_shared_gpu_database_url(os.getenv("LLM_TEXT_DATABASE_URL"))
        relay = PostgresLiveRelay.from_environment()
        self.engine = make_engine(url, pool_size=1, max_overflow=0)
        try:
            verify_schema_revision(self.engine)
        except BaseException:
            self.engine.dispose()
            raise
        self.store = JobStore(make_session_factory(self.engine), settings=None)
        self.loop = asyncio.Runner()
        self.worker = NativeWorker(
            nanbeige_runtime(), model_id=MODEL_ID, measure_vram=_observed_vram, live_relay=relay,
        )

    def close(self) -> None:
        try:
            self.loop.run(self.worker.aclose())
        finally:
            try:
                self.loop.close()
            finally:
                self.engine.dispose()

    def close_sync(self) -> None:
        """Interpreter-exit teardown without submitting to the default executor."""
        try:
            self.worker.runtime.close_sync()
        finally:
            self.engine.dispose()


_container: ContainerWorker | None = None


def _close_container() -> None:
    global _container
    container, _container = _container, None
    if container is not None:
        container.close()


def _shutdown_container() -> None:
    """atexit runs after executor shutdown; never schedule loop work here."""
    global _container
    container, _container = _container, None
    if container is not None:
        container.close_sync()


atexit.register(_shutdown_container)


@app.function(
    env=worker_environment("NANBEIGE", modal_config.get("environment") or ""),
    name=WORKER_NAME, image=image, secrets=[db_secret], volumes={"/weights": weights},
    gpu=gpu_type("NANBEIGE"), cpu=cpu_count("NANBEIGE", 2), memory=positive_int("NANBEIGE", "MEMORY_MIB", 8192, 1048576),
    scaledown_window=positive_int("NANBEIGE", "SCALEDOWN_SECONDS", 60, 1200), timeout=positive_int("NANBEIGE", "TIMEOUT_SECONDS", 900, 86400), retries=0,
    **container_limits("NANBEIGE"),
)
def llm_text_nanbeige_gpu_worker(run_id: str, claim_token: str, payload: dict) -> bool:
    global _container
    environment = os.getenv("LLM_TEXT_WORKER_ENVIRONMENT")
    if not environment:
        return False
    if _container is None:
        _container = ContainerWorker()
    container = _container
    try:
        return container.loop.run(container.worker.run(
            container.store, run_id, claim_token, payload,
            app=APP_NAME, function=WORKER_NAME, environment=environment,
        ))
    except BaseException:
        _close_container()
        raise
    finally:
        if container.worker.needs_replacement:
            _close_container()
