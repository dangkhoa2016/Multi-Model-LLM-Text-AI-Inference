"""Opt-in CPU-only Modal gateway. No GPU classes, weights or schedules.

Operator must first create the three named Secrets and migrate PostgreSQL.
Never deploy this file without selecting an authorized profile/environment.
"""
import modal
from multi_model_llm_text_ai_inference.autoscaling import container_limits, cpu_count, positive_int
from multi_model_llm_text_ai_inference.config import GATEWAY_ENV_KEYS, resource_name, runtime_environment

APP_NAME = resource_name("GATEWAY_APP_NAME", "multi-model-llm-text-ai-inference")
AUTH_SECRET_NAME = resource_name("AUTH_SECRET_NAME", "multi-model-llm-text-auth")
DATABASE_SECRET_NAME = resource_name("DATABASE_SECRET_NAME", "multi-model-llm-text-postgresql")

REDIS_SECRET_NAME = resource_name("REDIS_SECRET_NAME", "multi-model-llm-text-redis")
if len({AUTH_SECRET_NAME, DATABASE_SECRET_NAME, REDIS_SECRET_NAME}) != 3:
    raise ValueError("Gateway Secret names must be distinct")

app = modal.App(APP_NAME)
image = modal.Image.debian_slim(python_version="3.12").pip_install(
    "fastapi>=0.115,<1", "uvicorn>=0.30,<1", "sqlalchemy>=2,<3",
    "pydantic>=2.8,<3", "psycopg[binary]>=3.2,<4", "alembic>=1.13,<2",
    "httpx>=0.27,<1", "cryptography>=44,<50", "redis>=5,<7",
    "modal==1.6.4",  # Dispatch needs Modal SDK dependencies inside the gateway image.
).add_local_python_source("multi_model_llm_text_ai_inference")

# Missing Secrets fail at deployment rather than creating an unauthenticated app.
auth_secret = modal.Secret.from_name(AUTH_SECRET_NAME, required_keys=["LLM_TEXT_API_BEARER_TOKEN"])
database_secret = modal.Secret.from_name(DATABASE_SECRET_NAME, required_keys=["LLM_TEXT_DATABASE_URL"])
redis_secret = modal.Secret.from_name(REDIS_SECRET_NAME, required_keys=["LLM_TEXT_REDIS_URL"])


# Explicit non-secret deployment settings may be passed by the operator.
# Authentication and database credentials remain in the two existing Secrets.
gateway_env = runtime_environment(GATEWAY_ENV_KEYS)
gateway_timeout = positive_int("GATEWAY", "TIMEOUT_SECONDS", 300, 86400)
if gateway_timeout < float(gateway_env.get("LLM_TEXT_CHAT_WAIT_SECONDS", "240")) + 30:
    raise ValueError("Gateway timeout must cover the chat deadline plus 30 seconds")

# Hosted gateways share Redis protection even at one replica.
@app.function(name="llm_text_cpu_gateway", image=image,
              secrets=[database_secret, auth_secret, redis_secret], env=gateway_env,
              cpu=cpu_count("GATEWAY", 1.0), memory=positive_int("GATEWAY", "MEMORY_MIB", 512, 1048576),
              timeout=gateway_timeout, **container_limits("GATEWAY"))
@modal.asgi_app()
def cpu_gateway():
    from multi_model_llm_text_ai_inference.api import production_app
    return production_app()


@app.function(name="llm_text_cpu_mock_job_worker", image=image,
              secrets=[database_secret], cpu=cpu_count("CPU_MOCK", 0.5),
              memory=positive_int("CPU_MOCK", "MEMORY_MIB", 512, 1048576),
              min_containers=0, max_containers=positive_int("CPU_MOCK", "MAX_CONTAINERS", 2, 100),
              timeout=positive_int("CPU_MOCK", "TIMEOUT_SECONDS", 120, 86400))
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
        if not store.start_run(run_id, claim_token, expected_mode="modal-cpu-mock"):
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
