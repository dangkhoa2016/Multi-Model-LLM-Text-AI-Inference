import json

import pytest

from conftest import CLIENT_A, CLIENT_B, auth

PATH = "/v1/chat/completions"
BODY = {"model": "ornith_1_5_35b_a3b", "messages": [{"role": "user", "content": "Hello"}]}


def test_completions_replay_recovers_client_scoped_job(client):
    headers = {**auth(CLIENT_A), "Idempotency-Key": "completion-demo-01"}
    first = client.post(PATH, json=BODY, headers=headers)
    assert first.status_code == 200
    data = first.json()
    assert data["object"] == "chat.completion"
    assert data["choices"][0]["message"]["content"].startswith("CPU mock only")
    assert "usage" not in data
    assert first.headers["x-llm-text-mock"] == "true"
    location = first.headers["location"]
    job = client.get(location, headers=auth(CLIENT_A)).json()
    assert client.get(location, headers=auth(CLIENT_B)).status_code == 404
    assert job["request_id"] == first.headers["x-request-id"]
    replay = client.post(PATH, json=BODY, headers=headers)
    assert replay.json() == data
    assert client.post(PATH, json={**BODY, "temperature": 1}, headers=headers).status_code == 409


def test_completions_delivers_buffered_sse(client):
    response = client.post(PATH, json={**BODY, "stream": True,
        "messages": [{"role": "user", "content": [{"type": "text", "text": "Hello"}]}],
        "stream_options": {"include_usage": True},
    }, headers=auth())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [line[6:] for line in response.text.splitlines() if line.startswith("data: ")]
    assert events[-1] == "[DONE]"
    chunks = [json.loads(event) for event in events[:-1]]
    assert all(chunk["object"] == "chat.completion.chunk" for chunk in chunks)
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant"}
    assert "CPU mock only" in chunks[1]["choices"][0]["delta"]["content"]
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"


@pytest.mark.parametrize("extra", [
    {"tools": [{"type": "function", "function": {"name": "demo"}}]},
    {"tool_choice": "auto"},
    {"messages": [{"role": "tool", "content": "private sample"}]},
    {"n": 2},
])
def test_completions_rejects_unsupported_options_before_creating_job(client, extra):
    assert client.post(PATH, json={**BODY, **extra}).status_code == 401
    response = client.post(PATH, json={**BODY, **extra}, headers=auth())
    assert response.status_code == 422
    assert response.json()["error"]["type"] == "invalid_request_error"
    assert "private sample" not in response.text
    metrics = client.get("/v1/ops/metrics", headers=auth()).json()
    assert not metrics["run_counts_by_status"]


def test_completions_timeout_keeps_job_and_does_not_dispatch_again(client, monkeypatch):
    from multi_model_llm_text_ai_inference import api

    calls = []
    monkeypatch.setattr(api, "_CHAT_WAIT_SECONDS", 0.01)
    monkeypatch.setattr(api, "dispatch", lambda *args, **kwargs: calls.append(args[1]))
    headers = {**auth(), "Idempotency-Key": "completion-timeout"}
    first = client.post(PATH, json=BODY, headers=headers)
    assert first.status_code == 504
    assert first.json()["error"]["code"] == "job_timeout"
    job = client.get(first.headers["location"], headers=auth()).json()
    assert job["status"] == "queued"
    replay = client.post(PATH, json=BODY, headers=headers)
    assert replay.headers["x-request-id"] == first.headers["x-request-id"]
    assert client.get(replay.headers["location"], headers=auth()).json()["job_id"] == job["job_id"]
    assert len(calls) == 1
    metrics = client.get("/v1/ops/metrics", headers=auth()).json()
    assert metrics["oldest_job_with_queued_run_seconds"] >= 0
    assert metrics["uncertain_run_count"] == 0


def test_completed_real_result_preserves_usage_and_stop_reason(monkeypatch):
    import sys
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from conftest import OWNER
    from multi_model_llm_text_ai_inference.api import create_api
    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import Base, make_engine, make_session_factory
    from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run
    from multi_model_llm_text_ai_inference.jobs import JobStore

    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(owner_token=OWNER, mode="modal",
                        enabled_models=(BODY["model"],), gpu_worker_environment="fixture")
    store = JobStore(make_session_factory(engine), settings)
    monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)

    def from_name(app, function, *, environment_name):
        assert (app, function, environment_name) == (
            "multi-model-llm-text-ornith", "llm_text_ornith_gpu_worker", "fixture")
        def spawn(run_id, token, body):
            assert execute_fenced_gpu_run(
                store, run_id, token, body,
                lambda _: (
                    {"type": "text", "text": "Fixture answer", "finish_reason": "length"},
                    {"mock": False, "input_tokens": 5, "output_tokens": 9}),
                expected_model_id=BODY["model"])
            return SimpleNamespace(object_id="fixture-call")
        return SimpleNamespace(spawn=spawn)

    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        Function=SimpleNamespace(from_name=from_name)))
    try:
        with TestClient(create_api(settings, store=store)) as client:
            response = client.post(PATH, json=BODY, headers=auth())
            assert response.status_code == 200
            assert response.headers["x-llm-text-mock"] == "false"
            assert response.json()["choices"][0]["finish_reason"] == "length"
            assert response.json()["usage"] == {
                "prompt_tokens": 5, "completion_tokens": 9, "total_tokens": 14,
            }
            metrics = client.get("/v1/ops/metrics", headers=auth()).json()
            assert metrics["oldest_job_with_queued_run_seconds"] is None
    finally:
        engine.dispose()


def test_post_commit_database_error_returns_request_lookup(client, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from multi_model_llm_text_ai_inference.jobs import JobStore

    def unavailable(*args, **kwargs):
        raise OperationalError("sensitive database context", None, RuntimeError())

    with monkeypatch.context() as patch:
        patch.setattr(JobStore, "get", unavailable)
        response = client.post(PATH, json=BODY, headers=auth())
    assert response.status_code == 503
    assert response.headers["location"] == (
        "/v1/jobs/by-request/" + response.headers["x-request-id"]
    )
    assert "sensitive database context" not in response.text
    recovered = client.get(response.headers["location"], headers=auth())
    assert recovered.json()["status"] == "completed"


def test_blocking_dispatch_respects_response_deadline(client, monkeypatch):
    from threading import Event
    from multi_model_llm_text_ai_inference import api

    started, release, done = Event(), Event(), Event()

    def slow_dispatch(*args, **kwargs):
        started.set()
        try:
            release.wait(3)
        finally:
            done.set()

    monkeypatch.setattr(api, "_CHAT_WAIT_SECONDS", 0.25)
    monkeypatch.setattr(api, "dispatch", slow_dispatch)
    headers = {**auth(), "Idempotency-Key": "slow-dispatch-test"}
    try:
        response = client.post(PATH, json=BODY, headers=headers)
        assert started.is_set()
        assert response.status_code == 504
        assert response.headers["location"] == (
            "/v1/jobs/by-request/" + response.headers["x-request-id"]
        )
    finally:
        release.set()
        assert done.wait(5)


def test_blocking_poll_lookup_respects_response_deadline(client, monkeypatch):
    from threading import Event
    from multi_model_llm_text_ai_inference import api
    from multi_model_llm_text_ai_inference.jobs import JobStore

    original_get = JobStore.get
    calls = []
    started, release, done = Event(), Event(), Event()

    def delayed_get(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            started.set()
            try:
                release.wait(3)
            finally:
                done.set()
        return original_get(self, *args, **kwargs)

    monkeypatch.setattr(api, "_CHAT_WAIT_SECONDS", 0.3)
    monkeypatch.setattr(api, "_CHAT_POLL_SECONDS", 0.01)
    monkeypatch.setattr(api, "dispatch", lambda *args, **kwargs: None)
    monkeypatch.setattr(JobStore, "get", delayed_get)
    try:
        response = client.post(PATH, json=BODY, headers=auth())
        assert started.is_set()
        assert response.status_code == 504
        assert response.headers["location"].startswith("/v1/jobs/")
    finally:
        release.set()
        assert done.wait(5)
