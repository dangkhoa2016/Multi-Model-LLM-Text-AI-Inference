"""CPU-only contract tests for the GPU-validated Nanbeige Jinja parameters.

These tests mock subprocess and localhost HTTP completely: no model, GPU,
PostgreSQL or Modal services are contacted.
"""
from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

from multi_model_llm_text_ai_inference.engines import llama_cpp_q8 as adapter
from multi_model_llm_text_ai_inference.engines.llama_cpp_profiles import load_profile
from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError

ROOT = Path(__file__).resolve().parents[1]


def _payload() -> dict:
    return {
        "request_id": str(uuid4()),
        "model": "nanbeige4_3_33b",
        "purpose": "general_chat",
        "messages": [{"role": "user", "content": "Reply with exactly READY."}],
        "response_format": {"type": "text"},
        "model_config": {
            "max_output_tokens": 160,
            "temperature": 0,
            "top_p": 1,
        },
    }


def _fixture(monkeypatch, response: dict):
    profile = load_profile(ROOT / "models/nanbeige_q8.preflight.json")
    monkeypatch.setattr(adapter, "load_profile", lambda _: profile)
    verified = []
    monkeypatch.setattr(
        adapter, "verify_local_weights",
        lambda prof, path: verified.append((prof, path)),
    )
    monkeypatch.setattr(adapter, "_server_binary", lambda: "llama-server")
    monkeypatch.setattr(adapter, "_observed_vram", lambda: 25941)
    monkeypatch.setattr(adapter, "observed_gpu_name", lambda: "H100 80GB HBM3")
    launches = []
    bodies = []
    processes = []

    class Process:
        def __init__(self):
            self.terminated = False

        def poll(self):
            return None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

    def popen(args, **kwargs):
        proc = Process()
        processes.append(proc)
        launches.append((args, kwargs))
        return proc

    class Response:
        def __init__(self, body=None):
            self.status = 200
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self, n):
            assert n == -1
            return json.dumps(self.body).encode("utf-8")

    def urlopen(req, timeout):
        if isinstance(req, str):
            assert req == adapter.LOCAL_ENDPOINT + "/health"
            return Response()
        assert req.full_url == adapter.LOCAL_ENDPOINT + "/v1/chat/completions"
        assert req.get_method() == "POST"
        assert timeout == 86400
        bodies.append(json.loads(req.data))
        return Response(response)

    monkeypatch.setattr(adapter.subprocess, "Popen", popen)
    monkeypatch.setattr(adapter.request, "urlopen", urlopen)
    return launches, bodies, verified, processes


def test_real_smoke_compatible_nanbeige_request_flags(monkeypatch):
    launches, bodies, verified, processes = _fixture(monkeypatch, {
        "choices": [{
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": "READY"},
        }],
        "usage": {"prompt_tokens": 45, "completion_tokens": 2},
    })
    result, metrics = adapter.infer_q8(_payload(), model_id="nanbeige4_3_33b")
    assert result["text"] == "READY"
    assert result["model"] == "nanbeige4_3_33b"
    assert metrics["mock"] is False
    assert (metrics["input_tokens"], metrics["output_tokens"]) == (45, 2)
    assert metrics["observed_gpu_memory_mib"] == 25941
    assert len(launches) == len(bodies) == len(verified) == 1
    command, kwargs = launches[0]
    assert command.count("--jinja") == 1
    assert command[command.index("--host") + 1] == "127.0.0.1"
    assert command[command.index("--parallel") + 1] == "1"
    assert command[command.index("--n-gpu-layers") + 1] == "auto"
    assert command[command.index("--fit") + 1] == "on"
    assert command[command.index("--ctx-size") + 1] == "0"
    assert bodies[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert bodies[0]["max_tokens"] == 160
    assert bodies[0]["stream"] is False
    assert "content" not in str(kwargs)
    assert processes[0].terminated


def test_empty_reasoning_response_stays_a_safe_stage_code(monkeypatch):
    launches, bodies, _, processes = _fixture(monkeypatch, {
        "choices": [{
            "finish_reason": "length",
            "message": {
                "role": "assistant", "content": None,
                "reasoning_content": "Do not log this hidden reasoning",
            },
        }],
        "usage": {"prompt_tokens": 45, "completion_tokens": 160},
    })
    with pytest.raises(
        GpuStageError,
        match="GPU_STAGE_RESPONSE_EMPTY_NULL_LENGTH_REASONING",
    ) as error:
        adapter.infer_q8(_payload(), model_id="nanbeige4_3_33b")
    assert "Do not log this" not in str(error.value)
    assert len(launches) == len(bodies) == 1
    assert processes[0].terminated
