"""Optional, real PostgreSQL cross-process regression tests run by CI service.

Skipped locally unless LLM_TEXT_TEST_POSTGRESQL_URL is set. No GPU usage.
"""
from __future__ import annotations

import multiprocessing
import os
from uuid import uuid4

import pytest

from multi_model_llm_text_ai_inference.database import make_engine, verify_schema_revision


@pytest.fixture(scope="module")
def postgres_url():
    url = os.getenv("LLM_TEXT_TEST_POSTGRESQL_URL")
    if not url:
        pytest.skip("No PostgreSQL test service configured")
    if not url.startswith("postgresql+psycopg://"):
        pytest.fail("PostgreSQL test URL must use psycopg")
    engine = make_engine(url)
    try:
        verify_schema_revision(engine)
    finally:
        engine.dispose()
    return url


def _submit_from_process(url, client_id, request_id, start, output, max_pending=20, execute_mock=True):
    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import make_session_factory, make_engine
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from multi_model_llm_text_ai_inference.quotas import QuotaExceeded

    engine = make_engine(url)
    try:
        store = JobStore(make_session_factory(engine), Settings(
            owner_token="private-test-token-example-1234567", database_url=url,
            max_pending_runs_per_model=max_pending))
        payload = {
            "purpose": "general_chat", "model": "ornith_1_5_35b_a3b",
            "messages": [{"role": "user", "content": "Non-sensitive concurrency fixture"}],
            "model_config": {}, "response_format": {"type": "text", "schema_id": None},
            "context": None,
        }
        start.wait(timeout=20)
        result, created = store.submit(client_id=client_id, request_id=request_id,
                                       idempotency_key="same-key-12345678",
                                       payload=payload, models=["ornith_1_5_35b_a3b"],
                                       kind="generation")
        output.put(("ok", result["job_id"], created))
        if created and execute_mock:
            store.mock_dispatch(result["job_id"])
    except QuotaExceeded as exc:
        output.put(("quota", exc.scope))
    except Exception as exc:
        output.put(("error", type(exc).__name__))
    finally:
        engine.dispose()


def test_two_gateway_processes_share_idempotency_and_quota(postgres_url):
    ctx = multiprocessing.get_context("spawn")
    client_id = "ci_" + uuid4().hex[:22]
    request_id = str(uuid4())
    barrier = ctx.Barrier(2)
    result_queue = ctx.Queue()
    processes = [ctx.Process(target=_submit_from_process,
                             args=(postgres_url, client_id, request_id, barrier, result_queue))
                 for _ in range(2)]
    for process in processes:
        process.start()
    results = [result_queue.get(timeout=45) for _ in processes]
    for process in processes:
        process.join(timeout=30)
        assert process.exitcode == 0
    assert all(result[0] == "ok" for result in results), results
    assert len({result[1] for result in results}) == 1
    assert sum(result[2] for result in results) == 1


def test_two_clients_share_model_pending_capacity(postgres_url):
    """Two separate DB engines/processes must not both exceed a model slot."""
    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import make_session_factory
    from multi_model_llm_text_ai_inference.jobs import JobStore

    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(2)
    result_queue = ctx.Queue()
    workers = [ctx.Process(target=_submit_from_process,
                           args=(postgres_url, "ci_" + uuid4().hex[:22], str(uuid4()),
                                 barrier, result_queue, 1, False)) for _ in range(2)]
    for worker in workers:
        worker.start()
    results = [result_queue.get(timeout=45) for _ in workers]
    for worker in workers:
        worker.join(timeout=30)
        assert worker.exitcode == 0
    assert sum(result[0] == "ok" for result in results) == 1, results
    assert sum(result[0] == "quota" and result[1] == "pending_model_runs"
               for result in results) == 1, results
    # Explicit CPU cleanup of this test's queued run; no provider work.
    engine = make_engine(postgres_url)
    try:
        store = JobStore(make_session_factory(engine), Settings(
            owner_token="private-test-token-example-1234567", database_url=postgres_url))
        job_id = next(item[1] for item in results if item[0] == "ok")
        store.mock_dispatch(job_id)
    finally:
        engine.dispose()
