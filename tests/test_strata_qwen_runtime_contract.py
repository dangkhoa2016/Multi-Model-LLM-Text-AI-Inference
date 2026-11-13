"""CPU fake-runtime tests for Qwen's persistent Strata adapter."""
from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from multi_model_llm_text_ai_inference.engines import strata_qwen as adapter
from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError


def body():
    return {
        "request_id": str(uuid4()), "model": adapter.MODEL_ID,
        "purpose": "general_chat",
        "messages": [{"role": "user", "content": "Reply with exactly READY."}],
        "response_format": {"type": "text"},
        "model_config": {"max_output_tokens": 160, "temperature": 0},
    }


def setup_fake(monkeypatch, response: dict):
    monkeypatch.setattr(adapter, "_RUNTIME", adapter.StrataRuntime())
    monkeypatch.setattr(adapter, "verify_verified_weights", lambda: None)
    monkeypatch.setattr(adapter, "_observed_vram", lambda: 44945)
    monkeypatch.setattr(adapter, "_json_http", lambda *args, **kwargs: {
        "data": [{"id": "qwen3.8-flash-next-unsloth-ud-iq4_xs-v31"}],
    })
    invokes = []
    posts = []

    class Process:
        def poll(self):
            return None

        def terminate(self):
            invokes.append("terminate")

        def wait(self, timeout=None):
            return 0

    def run(argv, **kwargs):
        invokes.append(("run", list(argv)))
        return SimpleNamespace(returncode=0)

    def popen(argv, **kwargs):
        invokes.append(("popen", list(argv), kwargs))
        return Process()

    def urlopen(req, timeout):
        posts.append((req, timeout))

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self, amount):
                assert amount == -1
                return json.dumps(response).encode()

        return Response()

    monkeypatch.setattr(adapter.subprocess, "run", run)
    monkeypatch.setattr(adapter.subprocess, "Popen", popen)
    monkeypatch.setattr(adapter.request, "urlopen", urlopen)
    return invokes, posts


def test_v31_real_gpu_contract_mocked_transport(monkeypatch):
    invokes, posts = setup_fake(monkeypatch, {
        "choices": [{"finish_reason": "stop",
                     "message": {"role": "assistant", "content": "READY"}}],
        "usage": {"prompt_tokens": 57, "completion_tokens": 27},
        "timings": {"prompt_n": 12, "prompt_ms": 60, "prompt_per_second": 200,
                    "predicted_n": 27, "predicted_ms": 500, "predicted_per_second": 60},
    })
    result, metrics = adapter.infer_qwen(body())
    assert result["text"] == "READY"
    assert result["model"] == adapter.MODEL_ID
    assert metrics["mock"] is False and metrics["backend"] == "strata"
    assert metrics["quantization"] == "UD-IQ4_XS"
    assert metrics["observed_gpu_memory_mib"] == 44945
    assert metrics["total_tokens"] == 84
    assert metrics["prefill_tokens"] == 12 and metrics["reading_tokens_per_s"] == 200
    assert metrics["decode_ms"] == 500 and metrics["decode_tokens_per_s"] == 60
    assert "engine_ttft_ms" not in metrics and "engine_tpot_ms" not in metrics
    assert "decode_steps" not in metrics
    launch = [x for x in invokes if isinstance(x, tuple) and x[0] == "popen"]
    assert len(launch) == len(posts) == 1
    args, kwargs = launch[0][1:]
    assert args[args.index("--model") + 1] == "UD-IQ4_XS-v31"
    assert args[args.index("--model-path") + 1] == str(adapter.WEIGHTS_ROOT)
    assert args[args.index("--access") + 1] == "local"
    assert args[args.index("--parallel") + 1] == "1"
    assert kwargs["stdout"] == adapter.subprocess.DEVNULL
    sent = json.loads(posts[0][0].data)
    assert sent["messages"][0]["content"] == "Reply with exactly READY."
    assert sent["max_tokens"] == 160 and sent["stream"] is False
    assert posts[0][0].has_header("Authorization")
    assert "terminate" not in invokes
    adapter._RUNTIME.close()
    assert "terminate" in invokes
    assert any(isinstance(x, tuple) and x[0] == "run"
               and "--stop" in x[1] for x in invokes)


def test_empty_answer_raises_safe_code_and_no_retry(monkeypatch):
    invokes, posts = setup_fake(monkeypatch, {
        "choices": [{"finish_reason": "length",
                     "message": {"role": "assistant",
                                 "content": None,
                                 "reasoning_content": "Private reasoning never persisted"}}],
        "usage": {"prompt_tokens": 57, "completion_tokens": 160},
    })
    with pytest.raises(GpuStageError, match="GPU_STAGE_RESPONSE_EMPTY_NULL_LENGTH_REASONING") as exc:
        adapter.infer_qwen(body())
    assert "Private reasoning" not in str(exc.value)
    assert len(posts) == 1
    assert "terminate" in invokes


def test_wrong_provider_model_never_sends_chat(monkeypatch):
    invokes, posts = setup_fake(monkeypatch, {"choices": []})
    monkeypatch.setattr(adapter, "_json_http", lambda *args, **kwargs: {
        "data": [{"id": "wrong-provider-model"}],
    })
    with pytest.raises(GpuStageError, match="GPU_STAGE_SERVER_READY"):
        adapter.infer_qwen(body())
    assert not posts
    assert "terminate" in invokes


def test_warm_reuse_has_one_start_and_two_posts(monkeypatch):
    invokes, posts = setup_fake(monkeypatch, {
        "choices": [{"finish_reason": "stop",
                     "message": {"role": "assistant", "content": "READY"}}],
        "usage": {"prompt_tokens": 57, "completion_tokens": 27},
    })
    _, first = adapter.infer_qwen(body())
    _, second = adapter.infer_qwen(body())
    assert not first["runtime_reused"] and second["runtime_reused"]
    assert first["runtime_load_id"] == second["runtime_load_id"]
    assert second["runtime_startup_seconds"] == 0
    assert len([x for x in invokes if isinstance(x, tuple) and x[0] == "popen"]) == 1
    assert len(posts) == 2
    adapter._RUNTIME.close()
    assert invokes.count("terminate") == 1


def test_failed_warm_post_is_not_replayed(monkeypatch):
    invokes, posts = setup_fake(monkeypatch, {
        "choices": [{"finish_reason": "stop",
                     "message": {"role": "assistant", "content": "READY"}}],
        "usage": {"prompt_tokens": 57, "completion_tokens": 27},
    })
    adapter.infer_qwen(body())
    attempts = []
    def fail(req, timeout):
        attempts.append(req)
        raise TimeoutError("ambiguous")
    monkeypatch.setattr(adapter.request, "urlopen", fail)
    with pytest.raises(GpuStageError, match="GPU_STAGE_INFERENCE_HTTP"):
        adapter.infer_qwen(body())
    assert len(attempts) == 1
    assert len(posts) == 1
    assert invokes.count("terminate") == 1
    assert adapter._RUNTIME.proc is None
