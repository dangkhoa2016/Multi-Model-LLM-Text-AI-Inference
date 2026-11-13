"""Opt-in CPU-only Modal gateway. No GPU classes, weights or schedules.

Operator must first create the two named Secrets and migrate PostgreSQL.
Never deploy this file without selecting an authorized profile/environment.
"""
import modal

APP_NAME = "Multi-Model-LLM-Text-AI-Inference"
AUTH_SECRET_NAME = "multi-model-llm-text-auth"
DATABASE_SECRET_NAME = "multi-model-llm-text-postgresql"

app = modal.App(APP_NAME)
image = modal.Image.debian_slim(python_version="3.12").pip_install(
    "fastapi>=0.115,<1", "uvicorn>=0.30,<1", "sqlalchemy>=2,<3",
    "pydantic>=2.8,<3", "psycopg[binary]>=3.2,<4", "alembic>=1.13,<2",
    "modal==1.6.4",  # Dispatch needs Modal SDK dependencies inside the gateway image.
).add_local_python_source("multi_model_llm_text_ai_inference")

# Missing Secrets fail at deployment rather than creating an unauthenticated app.
auth_secret = modal.Secret.from_name(AUTH_SECRET_NAME, required_keys=["LLM_TEXT_OWNER_TOKEN"])
database_secret = modal.Secret.from_name(DATABASE_SECRET_NAME, required_keys=["LLM_TEXT_DATABASE_URL"])


# F-02 single-gateway policy: pre-auth rate limits and lockouts are process-local.
# Raising max_containers, including a live autoscaler override, requires shared
# edge/Redis/Valkey enforcement first. Deployment revisions may also overlap.
@app.function(name="llm_text_cpu_gateway", image=image,
              secrets=[database_secret, auth_secret],
              cpu=1.0, memory=512, min_containers=0, max_containers=1, timeout=120)
@modal.asgi_app()
def cpu_gateway():
    from multi_model_llm_text_ai_inference.api import production_app
    return production_app()


@app.function(name="llm_text_cpu_mock_job_worker", image=image,
              secrets=[database_secret], cpu=0.5, memory=512,
              min_containers=0, max_containers=2, timeout=120)
def cpu_mock_job_worker(run_id: str, claim_token: str) -> bool:
    """Execute only a previously claimed synthetic CPU run, never arbitrary text."""
    import os

    from multi_model_llm_text_ai_inference.database import (
        make_engine, make_session_factory, verify_schema_revision, Run,
    )
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from multi_model_llm_text_ai_inference.engines.mock import evaluate_mock

    from multi_model_llm_text_ai_inference.config import require_postgresql_database_url

    database_url = require_postgresql_database_url(os.environ.get("LLM_TEXT_DATABASE_URL"))
    engine = make_engine(database_url)
    try:
        verify_schema_revision(engine)
        store = JobStore(make_session_factory(engine), settings=None)
        if not store.start_run(run_id, claim_token):
            return False
        with store.session_factory() as session:
            record = session.get(Run, run_id)
            if record is None:
                return False
            model_id = record.model_id
        try:
            result, metrics = evaluate_mock(model_id)
            return store.finish_run(run_id, claim_token, result, metrics)
        except Exception:
            store.mark_run(run_id, claim_token, status="execution_uncertain",
                           error_code="CPU_MOCK_OUTCOME_UNKNOWN")
            return False
    finally:
        engine.dispose()
