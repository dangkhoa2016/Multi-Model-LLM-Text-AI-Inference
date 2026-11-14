"""Provider dispatch is mocked; no Modal connection, CPU container or GPU runs."""
from __future__ import annotations

import sys
from types import SimpleNamespace
from uuid import uuid4

from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, make_engine, make_session_factory
from multi_model_llm_text_ai_inference.dispatcher import dispatch
from multi_model_llm_text_ai_inference.jobs import JobStore


def test_remote_cpu_mode_only_spawns_claimed_run(monkeypatch):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), Settings(
        owner_token="owner-private-cpu-mock-token-123456", mode="modal-cpu-mock"))
    job, _ = store.submit(
        client_id="owner", request_id=str(uuid4()), idempotency_key=None,
        payload={"purpose": "general_chat", "messages": [{"role": "user", "content": "fixture"}],
                 "response_format": {"type": "text"}, "model_config": {},
                 "model": "ornith_1_5_35b_a3b"},
        models=["ornith_1_5_35b_a3b"], kind="generation")
    calls = []

    def spawn(run_id, token):
        calls.append((run_id, token))
        return SimpleNamespace(object_id="cpu-only-call")

    function = SimpleNamespace(from_name=lambda *args: SimpleNamespace(spawn=spawn))
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(Function=function))
    dispatch(store, job["job_id"], "modal-cpu-mock")
    assert len(calls) == 1
    assert store.get("owner", job["job_id"])["status"] == "dispatching"
    dispatch(store, job["job_id"], "modal-cpu-mock")
    assert len(calls) == 1
    assert store.start_run(*calls[0])
    assert store.finish_run(*calls[0], {"type": "mock"}, {})
    assert store.get("owner", job["job_id"])["status"] == "completed"


def test_failed_remote_spawn_is_uncertain_never_resubmitted(monkeypatch):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), Settings(
        owner_token="owner-private-cpu-mock-token-123456", mode="modal-cpu-mock"))
    job, _ = store.submit(
        client_id="owner", request_id=str(uuid4()), idempotency_key=None,
        payload={"purpose": "general_chat", "messages": [{"role": "user", "content": "fixture"}],
                 "response_format": {"type": "text"}, "model_config": {},
                 "model": "ornith_1_5_35b_a3b"},
        models=["ornith_1_5_35b_a3b"], kind="generation")
    counter = []

    def spawn(*args):
        counter.append(1)
        raise RuntimeError("Unknown provider outcome")

    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        Function=SimpleNamespace(from_name=lambda *args: SimpleNamespace(spawn=spawn))))
    dispatch(store, job["job_id"], "modal-cpu-mock")
    assert store.get("owner", job["job_id"])["status"] == "dispatch_uncertain"
    dispatch(store, job["job_id"], "modal-cpu-mock")
    assert len(counter) == 1


def test_fast_completed_worker_records_call_id_even_after_status_transition(monkeypatch):
    """Worker may finish before the gateway receives the Modal spawn call ID."""
    from sqlalchemy import select
    from multi_model_llm_text_ai_inference.database import Run

    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), Settings(
        owner_token="owner-private-cpu-mock-token-123456", mode="modal-cpu-mock"))
    job, _ = store.submit(
        client_id="owner", request_id=str(uuid4()), idempotency_key=None,
        payload={"purpose": "general_chat", "messages": [{"role": "user", "content": "fixture"}],
                 "response_format": {"type": "text"}, "model_config": {},
                 "model": "ornith_1_5_35b_a3b"},
        models=["ornith_1_5_35b_a3b"], kind="generation")

    def spawn(run_id, token):
        assert store.start_run(run_id, token)
        assert store.finish_run(run_id, token, {"type": "mock"}, {})
        return SimpleNamespace(object_id="synthetic-cpu-call-id")

    function = SimpleNamespace(from_name=lambda *args: SimpleNamespace(spawn=spawn))
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(Function=function))
    dispatch(store, job["job_id"], "modal-cpu-mock")
    with store.session_factory() as session:
        run = session.scalar(select(Run).where(Run.job_id == job["job_id"]))
        assert run.status == "completed"
        assert run.modal_call_id == "synthetic-cpu-call-id"
        assert not store.record_provider_call(run.id, run.claim_token, "second-call")
        assert not store.record_provider_call(run.id, str(uuid4()), "unauthorized-call")
    engine.dispose()
