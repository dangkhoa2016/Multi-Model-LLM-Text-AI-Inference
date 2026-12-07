"""Real loopback TCP/SSE + real SQLite durable authority, synthetic model only."""
from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, make_engine, make_session_factory
from multi_model_llm_text_ai_inference.jobs import JobStore
from multi_model_llm_text_ai_inference.native_http import NativeHTTP
from multi_model_llm_text_ai_inference.native_protocol import NANBEIGE, native_events
from multi_model_llm_text_ai_inference.native_worker import NativeWorker
from multi_model_llm_text_ai_inference.schemas import GenerationRequest
from test_native_durable_binding import OWNER, payload


def frame(value):
    return ("data: " + json.dumps(value) + "\n\n").encode()


@pytest.fixture
def native_server():
    release = threading.Event()
    requests = []
    mode = ["normal"]

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            if self.path != "/v1/chat/completions":
                self.send_error(404)
                return
            if mode[0] == "redirect":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:1/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            first = frame({"choices": [{"index": 0, "delta": {"content": "RE"}}]})
            rest = b"".join([
                frame({"choices": [{"index": 0, "delta": {"content": "ADY"}}]}),
                frame({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}),
                frame({"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 2,
                                                 "total_tokens": 14}}),
                b"data: [DONE]\n\n" if mode[0] != "truncated" else b"",
            ])
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(first) + len(rest)))
            self.end_headers()
            try:
                self.wfile.write(first)
                self.wfile.flush()
                if mode[0] == "gated":
                    release.wait(2)
                self.wfile.write(rest)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port, requests, mode, release
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_first_delta_before_terminal(native_server):
    port, requests, mode, release = native_server
    mode[0] = "gated"
    async def go():
        runtime = NativeHTTP(port=port, verify_identity=lambda: None)
        try:
            async with runtime.completion({"stream": True}) as response:
                events = native_events(response, 48)
                assert await asyncio.wait_for(anext(events), 1) == ("content", "RE")
                assert not release.is_set()
                assert "llm_text_runtime_metrics" not in response.extensions
                release.set()
                rest = [event async for event in events]
                assert rest[0] == ("content", "ADY")
                assert rest[-1][0] == "terminal"
            assert response.extensions["llm_text_runtime_metrics"]["inference_http_seconds"] >= 0
        finally:
            await runtime.aclose()
    asyncio.run(go())
    assert len(requests) == 1


@pytest.mark.parametrize("case", ["normal", "truncated", "redirect", "identity"])
def test_http_durable_binding(native_server, monkeypatch, case):
    monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)
    port, requests, mode, _ = native_server
    mode[0] = case
    checks = []
    def verify():
        checks.append(True)
        if case == "identity" and len(checks) == 2:
            raise ValueError("synthetic identity drift")
    cfg = Settings(mode="modal", owner_token=OWNER, enabled_models=(NANBEIGE,),
                   gpu_worker_environment="offline-loopback-test")
    route = cfg.resolve_route(NANBEIGE)
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), cfg)
    async def go():
        runtime = NativeHTTP(port=port, verify_identity=verify)
        worker = NativeWorker(runtime, model_id=NANBEIGE, measure_vram=lambda: 0)
        try:
            # Two distinct jobs share the same HTTP transport on success.
            for index in range(2 if case == "normal" else 1):
                data = GenerationRequest.model_validate(payload(NANBEIGE)).model_dump(mode="json", by_alias=True)
                job, created = store.submit(client_id="owner", request_id=data["request_id"],
                    idempotency_key=None, payload=data, models=[NANBEIGE], kind="generation")
                assert created
                run_id = store.queued_run_ids(job["job_id"])[0]
                token = store.claim_run(run_id, expected_job_id=job["job_id"], expected_route=route)
                assert token
                args = dict(app=route.worker_app, function=route.worker_function, environment=route.worker_environment)
                assert not await worker.run(store, run_id, "invalid", data, **args)
                assert len(requests) == index
                assert await worker.run(store, run_id, token, data, **args) == (case == "normal")
                assert not await worker.run(store, run_id, token, data, **args)
                assert len(requests) == index + 1
                saved = store.get("owner", job["job_id"])
                assert saved["status"] == ("completed" if case == "normal" else "execution_uncertain")
                if case == "normal":
                    assert saved["result"]["text"] == "READY"
                    assert saved["metrics"]["output_tokens"] == 2
                    assert saved["metrics"]["inference_http_seconds"] >= 0
                    assert "runtime_reused" not in saved["metrics"]
                    assert "runtime_startup_seconds" not in saved["metrics"]
                else:
                    assert not saved["result"] and not saved["metrics"]
            if case == "normal":
                assert len(checks) == 4
            else:
                assert runtime._fenced
        finally:
            await worker.aclose()
    try:
        asyncio.run(go())
    finally:
        engine.dispose()


def test_http_rejects_invalid_configuration():
    for port in (0, 65536, True):
        with pytest.raises(ValueError):
            NativeHTTP(port=port, verify_identity=lambda: None)
    with pytest.raises(ValueError):
        NativeHTTP(port=12345, verify_identity=lambda: None, deadline_seconds=1, read_seconds=2)


@pytest.mark.parametrize("case", ["ok", "sink_failure", "identity_failure"])
def test_provisional_delta_before_durable_commit(native_server, monkeypatch, case):
    monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)
    port, requests, mode, release = native_server
    mode[0] = "gated"
    cfg = Settings(mode="modal", owner_token=OWNER, enabled_models=(NANBEIGE,),
                   gpu_worker_environment="offline-loopback-test")
    route = cfg.resolve_route(NANBEIGE)
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), cfg)
    checks = []
    chunks = []
    statuses = []

    def verify():
        checks.append(True)
        if case == "identity_failure" and len(checks) == 2:
            raise ValueError("synthetic identity drift")

    async def go():
        runtime = NativeHTTP(port=port, verify_identity=verify)
        worker = NativeWorker(runtime, model_id=NANBEIGE, measure_vram=lambda: 0)
        try:
            data = GenerationRequest.model_validate(payload(NANBEIGE)).model_dump(
                mode="json", by_alias=True)
            job, created = store.submit(
                client_id="owner", request_id=data["request_id"],
                idempotency_key=None, payload=data, models=[NANBEIGE], kind="generation")
            assert created
            job_id = job["job_id"]
            run_id = store.queued_run_ids(job_id)[0]
            token = store.claim_run(run_id, expected_job_id=job_id, expected_route=route)
            assert token

            async def on_delta(value):
                chunks.append(value)
                current = await asyncio.to_thread(store.get, "owner", job_id)
                statuses.append(current["status"])
                assert current["status"] == "running"
                assert not current["result"]
                if len(chunks) == 1:
                    assert value == "RE"
                    assert not release.is_set()
                    release.set()
                if case == "sink_failure":
                    raise RuntimeError("synthetic consumer failure")

            args = dict(app=route.worker_app, function=route.worker_function,
                        environment=route.worker_environment, on_delta=on_delta)
            assert not await worker.run(store, run_id, "wrong-token", data, **args)
            assert not chunks and not requests
            committed = await worker.run(store, run_id, token, data, **args)
            assert committed == (case == "ok")
            saved = store.get("owner", job_id)
            assert saved["status"] == ("completed" if committed else "execution_uncertain")
            if committed:
                assert saved["result"]["text"] == "".join(chunks) == "READY"
            else:
                assert not saved["result"]
            assert chunks == (["RE"] if case == "sink_failure" else ["RE", "ADY"])
            assert statuses == ["running"] * len(chunks)
            count = len(chunks)
            assert not await worker.run(store, run_id, token, data, **args)
            assert len(chunks) == count and len(requests) == 1
        finally:
            release.set()
            await worker.aclose()

    try:
        asyncio.run(go())
    finally:
        engine.dispose()


def test_cancelled_worker_never_commits_provisional_text(native_server, monkeypatch):
    monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)
    port, requests, mode, release = native_server
    mode[0] = "gated"
    cfg = Settings(mode="modal", owner_token=OWNER, enabled_models=(NANBEIGE,),
                   gpu_worker_environment="offline-loopback-test")
    route = cfg.resolve_route(NANBEIGE)
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), cfg)

    async def go():
        runtime = NativeHTTP(port=port, verify_identity=lambda: None)
        worker = NativeWorker(runtime, model_id=NANBEIGE, measure_vram=lambda: 0)
        data = GenerationRequest.model_validate(payload(NANBEIGE)).model_dump(
            mode="json", by_alias=True)
        job, created = store.submit(client_id="owner", request_id=data["request_id"],
            idempotency_key=None, payload=data, models=[NANBEIGE], kind="generation")
        assert created
        run_id = store.queued_run_ids(job["job_id"])[0]
        token = store.claim_run(run_id, expected_job_id=job["job_id"], expected_route=route)
        assert token
        first = asyncio.Event()
        chunks = []

        async def on_delta(value):
            chunks.append(value)
            first.set()
            await asyncio.Event().wait()

        task = asyncio.create_task(worker.run(
            store, run_id, token, data, app=route.worker_app,
            function=route.worker_function, environment=route.worker_environment,
            on_delta=on_delta))
        try:
            await asyncio.wait_for(first.wait(), 3)
            assert chunks == ["RE"]
            saved = store.get("owner", job["job_id"])
            assert saved["status"] == "running" and saved["result"] is None
            task.cancel()
            await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 3)
            assert runtime._fenced and runtime._closed and not runtime._active
            saved = store.get("owner", job["job_id"])
            assert saved["status"] == "execution_uncertain" and saved["result"] is None
            assert len(requests) == 1 and chunks == ["RE"]
            with pytest.raises(RuntimeError, match="unavailable"):
                await worker.run(store, run_id, token, data, app=route.worker_app,
                    function=route.worker_function, environment=route.worker_environment)
            assert len(requests) == 1
        finally:
            release.set()
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await worker.aclose()

    try:
        asyncio.run(go())
    finally:
        engine.dispose()
