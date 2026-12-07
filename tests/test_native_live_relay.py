"""Actual local PostgreSQL + TCP gateway + separate CPU worker, synthetic model."""
from __future__ import annotations

import asyncio
import json
import multiprocessing
import os
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from multi_model_llm_text_ai_inference import api as api_module
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, make_engine, make_session_factory
from multi_model_llm_text_ai_inference.jobs import JobStore
from multi_model_llm_text_ai_inference.live_relay import PostgresLiveRelay, StreamAddress, _seal, open_event
from multi_model_llm_text_ai_inference.native_http import NativeHTTP
from multi_model_llm_text_ai_inference.native_protocol import NANBEIGE
from multi_model_llm_text_ai_inference.native_worker import NativeWorker
from test_native_durable_binding import OWNER
from test_native_http import native_server as native_server


def _worker(dsn, run_id, token, payload, port, route, fail_identity):
    engine = make_engine(dsn.replace("postgresql://", "postgresql+psycopg://", 1))
    store = JobStore(make_session_factory(engine), None)
    checks = 0

    def verify():
        nonlocal checks
        checks += 1
        if fail_identity and checks == 2:
            raise ValueError("synthetic identity failure")

    async def go():
        runtime = NativeHTTP(port=port, verify_identity=verify)
        worker = NativeWorker(runtime, model_id=NANBEIGE, measure_vram=lambda: 0,
                              live_relay=PostgresLiveRelay(dsn))
        try:
            outcome = await worker.run(store, run_id, token, payload, app=route.worker_app,
                                       function=route.worker_function, environment=route.worker_environment)
            assert outcome == (not fail_identity)
        finally:
            await worker.aclose()

    try:
        asyncio.run(go())
    finally:
        engine.dispose()


def test_live_envelope_attempt_binding():
    pytest.importorskip("cryptography")
    address = StreamAddress.owned("owner", "request-1")
    envelope = _seal(address, "run-1", "token-1", 0, "synthetic private text")
    assert "synthetic private text" not in envelope
    assert open_event(address, "run-1", "token-1", envelope) == (0, "synthetic private text")
    for wrong_address, wrong_run, wrong_token in [
        (StreamAddress.owned("other", "request-1"), "run-1", "token-1"),
        (address, "run-2", "token-1"), (address, "run-1", "token-2"),
    ]:
        with pytest.raises(ValueError):
            open_event(wrong_address, wrong_run, wrong_token, envelope)


@pytest.mark.parametrize("fail_identity", [False, True])
def test_live_cross_process_actual_postgres(native_server, monkeypatch, fail_identity):
    dsn = os.environ.get("LLM_TEXT_LOCAL_LIVE_TEST_DSN")
    if not dsn:
        pytest.skip("explicit disposable local PostgreSQL required")
    pytest.importorskip("cryptography")
    # This fixture must never be pointed at any external or existing database.
    if not dsn.startswith("postgresql://ubuntu@/postgres?host=/tmp/llm-live-pg."):
        pytest.fail("not a disposable local Unix socket")
    monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)
    port, requests, mode, release = native_server
    mode[0] = "gated"
    cfg = Settings(mode="modal", owner_token=OWNER, enabled_models=(NANBEIGE,),
                   gpu_worker_environment="offline-live-relay")
    route = cfg.resolve_route(NANBEIGE)
    engine = make_engine(dsn.replace("postgresql://", "postgresql+psycopg://", 1))
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), cfg)
    relay = PostgresLiveRelay(dsn)
    processes = []
    job_ids = []

    def dispatch(authority, job_id, mode, payload=None):
        run_id = authority.queued_run_ids(job_id)[0]
        token = authority.claim_run(run_id, expected_job_id=job_id, expected_route=route)
        assert token and payload
        job_ids.append(job_id)
        process = multiprocessing.get_context("spawn").Process(
            target=_worker, args=(dsn, run_id, token, payload, port, route, fail_identity))
        processes.append(process)
        process.start()

    monkeypatch.setattr(api_module, "dispatch", dispatch)
    app = api_module.create_api(cfg, store=store, live_relay=relay)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    gateway_port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.started
        body = {"model": NANBEIGE, "messages": [{"role": "user", "content": "Synthetic test"}],
                "max_tokens": 48, "stream": True, "stream_options": {"include_usage": True}}
        contents = []
        done = False
        errors = []
        usage = None
        with httpx.Client(base_url=f"http://127.0.0.1:{gateway_port}", timeout=15,
                          trust_env=False) as client:
            with client.stream("POST", "/v1/chat/completions", json=body,
                               headers={"Authorization": f"Bearer {OWNER}"}) as response:
                assert response.status_code == 200
                assert response.headers["X-LLM-Text-Streaming"] == "provisional-relay"
                for line in response.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    if line == "data: [DONE]":
                        done = True
                        continue
                    event = json.loads(line[6:])
                    if "error" in event:
                        errors.append(event["error"]["code"])
                        continue
                    if "usage" in event:
                        usage = event["usage"]
                    choices = event.get("choices", [])
                    delta = choices[0]["delta"].get("content") if choices else None
                    if delta:
                        contents.append(delta)
                        if len(contents) == 1:
                            assert delta == "RE" and not release.is_set()
                            saved = store.get("owner", job_ids[0])
                            assert saved["status"] == "running" and saved["result"] is None
                            run_id = saved["runs"][0]["run_id"]
                            assert relay.owned_attempt(store, "foreign", job_ids[0], run_id) is None
                            with pytest.raises(RuntimeError, match="fence"):
                                relay.publish(store, run_id, "wrong-token", 0, "rejected")
                            release.set()
            assert len(requests) == 1
        assert contents[0] == "RE"
        assert done == (not fail_identity)
        assert errors == (["live_stream_incomplete"] if fail_identity else [])
        saved = store.get("owner", job_ids[0])
        if fail_identity:
            assert saved["status"] == "execution_uncertain" and saved["result"] is None
        else:
            assert saved["status"] == "completed" and saved["result"]["text"] == "READY"
            assert "".join(contents) == "READY"
            assert usage == {"prompt_tokens": 12, "completion_tokens": 2, "total_tokens": 14}
        processes[0].join(5)
        assert processes[0].exitcode == 0
    finally:
        release.set()
        server.should_exit = True
        thread.join(5)
        sock.close()
        for process in processes:
            if process.is_alive():
                process.terminate()
            process.join(5)
        engine.dispose()


def test_live_relay_direct_database_reuse_requires_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("LLM_TEXT_LIVE_POSTGRESQL_DSN", raising=False)
    monkeypatch.delenv("LLM_TEXT_LIVE_FROM_DATABASE_URL", raising=False)
    url = "postgresql+psycopg://fixture:synthetic@db.example/llm_fixture?sslmode=require"
    monkeypatch.setenv("LLM_TEXT_DATABASE_URL", url)
    assert PostgresLiveRelay.from_environment() is None
    monkeypatch.setenv("LLM_TEXT_LIVE_FROM_DATABASE_URL", "1")
    relay = PostgresLiveRelay.from_environment()
    assert relay is not None
    assert relay._dsn == url.replace("postgresql+psycopg://", "postgresql://")
    monkeypatch.setenv("LLM_TEXT_DATABASE_URL", "sqlite:///unsafe.db")
    with pytest.raises(ValueError):
        PostgresLiveRelay.from_environment()
    monkeypatch.setenv("LLM_TEXT_LIVE_POSTGRESQL_DSN", "postgresql://fixture@db.example/llm_fixture")
    assert PostgresLiveRelay.from_environment() is not None
