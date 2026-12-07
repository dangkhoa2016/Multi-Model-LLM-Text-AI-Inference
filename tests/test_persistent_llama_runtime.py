"""Exercise process ownership with a synthetic server over actual loopback HTTP."""
import asyncio
import os
import socket
import sys

import pytest

from multi_model_llm_text_ai_inference.engines import llama_cpp_q8

SERVER = """
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        if body.get("stream"):
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            rows = [
                {"choices": [{"index": 0, "delta": {"content": "READY"}}]},
                {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
                {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 2,
                                           "total_tokens": 14},
                 "timings": {"prompt_n": 10, "prompt_ms": 50, "predicted_n": 2, "predicted_ms": 20}},
            ]
            for row in rows:
                self.wfile.write(("data: " + json.dumps(row) + "\\n\\n").encode())
            self.wfile.write(b"data: [DONE]\\n\\n")
        else:
            self.end_headers()
            self.wfile.write(str(os.getpid()).encode())

HTTPServer(("127.0.0.1", int(sys.argv[1])), Server).serve_forever()
"""


def test_runtime_reuses_server_and_fences_after_cleanup():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    runtime_type = getattr(llama_cpp_q8, "PersistentLlamaRuntime", None)
    assert runtime_type is not None
    runtime = runtime_type(lambda: [sys.executable, "-c", SERVER, str(port)], port=port)

    async def check():
        try:
            async with runtime.completion({"request": 1}) as response:
                first_pid = int(await response.aread())
            first_metrics = response.extensions["llm_text_runtime_metrics"]
            assert first_metrics["runtime_reused"] is False
            assert first_metrics["runtime_startup_seconds"] > 0
            assert first_metrics["inference_http_seconds"] >= 0
            first_load_id = runtime.load_id
            async with runtime.completion({"request": 2}) as response:
                assert int(await response.aread()) == first_pid
                assert "llm_text_runtime_metrics" not in response.extensions
            second_metrics = response.extensions["llm_text_runtime_metrics"]
            assert second_metrics["runtime_reused"] is True
            assert second_metrics["runtime_startup_seconds"] == 0
            assert second_metrics["inference_http_seconds"] >= 0
            assert first_metrics["runtime_reused"] is False
            assert runtime.load_id == first_load_id and first_load_id
        finally:
            await runtime.aclose()
        with pytest.raises(ProcessLookupError):
            os.kill(first_pid, 0)
        with pytest.raises(RuntimeError):
            async with runtime.completion({}):
                pytest.fail("Closed runtime accepted a request")

    asyncio.run(check())


def test_close_sync_reaps_owned_process_without_event_loop():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    runtime_type = getattr(llama_cpp_q8, "PersistentLlamaRuntime", None)
    assert runtime_type is not None
    runtime = runtime_type(lambda: [sys.executable, "-c", SERVER, str(port)], port=port)

    async def start():
        async with runtime.completion({"request": 1}) as response:
            return int(await response.aread())

    pid = asyncio.run(start())
    os.kill(pid, 0)
    runtime.close_sync()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)

    async def refused():
        with pytest.raises(RuntimeError):
            async with runtime.completion({}):
                pytest.fail("Closed runtime accepted a request")

    asyncio.run(refused())


@pytest.mark.parametrize("model_id", ["ornith_1_5_35b_a3b", "muse_glimmer_30b"])
def test_buffered_runtime_reuses_and_never_replays(monkeypatch, model_id):
    import json
    from types import SimpleNamespace
    from uuid import uuid4

    from multi_model_llm_text_ai_inference.engines import llama_cpp_q8 as a
    from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError
    from multi_model_llm_text_ai_inference.schemas import GenerationRequest

    starts, posts, stopped, prepared = [], [], [], []

    class Process:
        def poll(self):
            return None

        def terminate(self):
            stopped.append(1)

        def wait(self, timeout):
            return 0

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, _):
            return json.dumps({
                "choices": [{"message": {"role": "assistant", "content": "79"},
                             "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 2},
                "timings": {"prompt_n": 5, "prompt_ms": 20, "predicted_n": 2, "predicted_ms": 40},
            }).encode()

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def bind(self, address):
            assert address == ("127.0.0.1", 38173)

    def popen(command, **kwargs):
        starts.append(command)
        return Process()

    def open_http(req, timeout):
        if not isinstance(req, str):
            posts.append(json.loads(req.data))
            if len(posts) == 3:
                raise TimeoutError("ambiguous outcome")
        return Response()

    def prepare():
        prepared.append(1)
        return ["llama-server"], lambda: None

    monkeypatch.setattr(a, "socket", SimpleNamespace(socket=Socket))
    monkeypatch.setattr(a.subprocess, "Popen", popen)
    monkeypatch.setattr(a.request, "urlopen", open_http)
    monkeypatch.setattr(a, "_observed_vram", lambda: 37000)
    monkeypatch.setattr(a, "observed_gpu_name", lambda: "H100 80GB HBM3")
    runtime = a.BufferedLlamaRuntime(prepare)
    def payload(content):
        return GenerationRequest.model_validate({
            "request_id": str(uuid4()), "model": model_id,
            "purpose": "general_chat", "messages": [{"role": "user", "content": content}],
            "response_format": {"type": "text"},
            "model_config": {"temperature": 0, "max_output_tokens": 64},
        })
    first = runtime.infer(payload("123 - 44"), model_id)[1]
    second = runtime.infer(payload("New independent prompt"), model_id)[1]
    assert first["prefill_tokens"] == 5 and first["reading_tokens_per_s"] == 250
    assert first["decode_steps"] == 1 and first["decode_tokens_per_s"] == 25
    assert first["engine_ttft_ms"] == 20 and first["engine_tpot_ms"] == 40
    assert not first["runtime_reused"] and second["runtime_reused"]
    assert first["runtime_load_id"] == second["runtime_load_id"]
    assert second["runtime_startup_seconds"] == 0
    assert len(starts) == len(prepared) == 1
    assert len(posts) == 2 and not stopped
    assert posts[1]["messages"] == [{"role": "user", "content": "New independent prompt"}]
    with pytest.raises(GpuStageError, match="GPU_STAGE_INFERENCE_HTTP"):
        runtime.infer(payload("Do not replay"), model_id)
    assert len(posts) == 3 and len(stopped) == 1
    assert runtime.load_id is None


def test_persistent_runtime_telemetry_reaches_durable_jobs(monkeypatch):
    from multi_model_llm_text_ai_inference import native_worker
    from multi_model_llm_text_ai_inference.config import Settings
    from multi_model_llm_text_ai_inference.database import Base, make_engine, make_session_factory
    from multi_model_llm_text_ai_inference.jobs import JobStore
    from multi_model_llm_text_ai_inference.native_protocol import NANBEIGE
    from multi_model_llm_text_ai_inference.schemas import GenerationRequest
    from test_native_durable_binding import OWNER, payload

    monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)
    monkeypatch.setattr(native_worker, "observed_gpu_name", lambda: "synthetic CPU fixture")
    cfg = Settings(mode="modal", owner_token=OWNER, enabled_models=(NANBEIGE,),
                   gpu_worker_environment="offline-loopback-test")
    route = cfg.resolve_route(NANBEIGE)
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), cfg)

    def new_worker():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        runtime = llama_cpp_q8.PersistentLlamaRuntime(
            lambda: [sys.executable, "-c", SERVER, str(port)], port=port)
        return native_worker.NativeWorker(runtime, model_id=NANBEIGE, measure_vram=lambda: 0)

    async def run(worker):
        data = GenerationRequest.model_validate(payload(NANBEIGE)).model_dump(mode="json", by_alias=True)
        job, created = store.submit(client_id="owner", request_id=data["request_id"],
            idempotency_key=None, payload=data, models=[NANBEIGE], kind="generation")
        assert created
        run_id = store.queued_run_ids(job["job_id"])[0]
        token = store.claim_run(run_id, expected_job_id=job["job_id"], expected_route=route)
        assert token
        assert await worker.run(store, run_id, token, data, app=route.worker_app,
            function=route.worker_function, environment=route.worker_environment)
        saved = store.get("owner", job["job_id"])
        assert saved["status"] == "completed" and saved["result"]["text"] == "READY"
        metrics = saved["metrics"]
        assert metrics["engine_ttft_ms"] == 50 and metrics["engine_tpot_ms"] == 20
        assert metrics["inference_http_seconds"] >= 0
        assert "cold_start_ms" not in metrics and "peak_gpu_memory_mib" not in metrics
        return metrics

    async def check():
        worker = new_worker()
        try:
            first = await run(worker)
            second = await run(worker)
        finally:
            await worker.aclose()
        replacement = new_worker()
        try:
            third = await run(replacement)
        finally:
            await replacement.aclose()
        assert first["runtime_reused"] is False and third["runtime_reused"] is False
        assert first["runtime_startup_seconds"] > 0 and third["runtime_startup_seconds"] > 0
        assert second["runtime_reused"] is True and second["runtime_startup_seconds"] == 0
        assert first["runtime_load_id"] == second["runtime_load_id"] != third["runtime_load_id"]

    try:
        asyncio.run(check())
    finally:
        engine.dispose()
