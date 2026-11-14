"""CPU-only Q8 runtime contract tests: never start llama-server or GPU."""
from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

from multi_model_llm_text_ai_inference.engines import llama_cpp_q8 as adapter
from multi_model_llm_text_ai_inference.engines.llama_cpp_profiles import load_profile
from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError
from multi_model_llm_text_ai_inference.schemas import GenerationRequest


ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ("ornith_1_5_35b_a3b", "ornith_q8.preflight.json", False),
    ("nanbeige4_3_33b", "nanbeige_q8.preflight.json", True),
)


def _payload(model_id: str) -> dict:
    return GenerationRequest.model_validate({
        "request_id": str(uuid4()),
        "model": model_id,
        "purpose": "general_chat",
        "messages": [{"role": "user", "content": "Reply with exactly READY."}],
        "response_format": {"type": "text"},
        "model_config": {"temperature": 0, "max_output_tokens": 8},
    }).model_dump(mode="json", by_alias=True)


class _FakeProcess:
    def __init__(self, command, calls):
        calls.append(command)
        self.terminated = False

    def poll(self):
        return None

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=10):
        assert self.terminated
        return 0


class _FakeResponse:
    status = 200

    def __init__(self, data=b""):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self, _limit):
        return self.data


@pytest.mark.parametrize("model_id,profile_file,uses_jinja", CASES)
def test_q8_adapter_constructs_private_llama_server_and_parses_response(
    monkeypatch, model_id, profile_file, uses_jinja,
):
    calls = []
    health_urls = []
    verified_paths = []

    monkeypatch.setattr(
        adapter, "load_profile",
        lambda _path: load_profile(ROOT / "models" / profile_file),
    )
    monkeypatch.setattr(
        adapter, "verify_local_weights",
        lambda profile, path: verified_paths.append((profile, path)),
    )
    monkeypatch.setattr(adapter, "_server_binary", lambda: "/app/llama-server")
    monkeypatch.setattr(adapter, "_observed_vram", lambda: 37000)
    monkeypatch.setattr(adapter, "observed_gpu_name", lambda: "H100 80GB HBM3")
    monkeypatch.setattr(
        adapter.subprocess, "Popen",
        lambda command, **_kwargs: _FakeProcess(command, calls),
    )

    result_body = json.dumps({
        "choices": [{
            "message": {"role": "assistant", "content": "READY"},
            "finish_reason": "stop",
        }],
        "usage": {"prompt_tokens": 14, "completion_tokens": 1},
    }).encode("utf-8")

    def urlopen(req, timeout=2):
        url = req if isinstance(req, str) else req.full_url
        if url.endswith("/health"):
            health_urls.append(url)
            return _FakeResponse()
        assert url == "http://127.0.0.1:38173/v1/chat/completions"
        assert timeout == 86400
        body = json.loads(req.data)
        assert body["messages"] == [{"role": "user", "content": "Reply with exactly READY."}]
        assert body["temperature"] == 0
        assert body["max_tokens"] == 8
        if uses_jinja:
            assert body["chat_template_kwargs"] == {"enable_thinking": False}
        else:
            assert "chat_template_kwargs" not in body
        return _FakeResponse(result_body)

    monkeypatch.setattr(adapter.request, "urlopen", urlopen)

    result, metrics = adapter.infer_q8(_payload(model_id), model_id=model_id)
    assert result["type"] == "text"
    assert result["text"] == "READY"
    assert result["model"] == model_id
    assert metrics["mock"] is False
    assert metrics["gpu"] == "H100 80GB HBM3"
    assert metrics["quantization"] == "Q8_0"
    assert metrics["input_tokens"] == 14
    assert metrics["output_tokens"] == 1
    assert metrics["total_tokens"] == 15
    assert metrics["observed_gpu_memory_mib"] == 37000
    assert metrics["worker_elapsed_seconds"] >= 0
    assert len(verified_paths) == 1
    assert verified_paths[0][1].name == verified_paths[0][0].filename
    assert len(health_urls) == 1
    assert len(calls) == 1
    command = calls[0]
    assert command[0] == "/app/llama-server"
    assert command[command.index("--host") + 1] == "127.0.0.1"
    assert command[command.index("--ctx-size") + 1] == "0"
    assert command[command.index("--n-gpu-layers") + 1] == (
        "auto" if uses_jinja else "99"
    )
    assert command[command.index("--parallel") + 1] == "1"
    assert ("--jinja" in command) is uses_jinja
    assert ("--fit" in command) is uses_jinja
    if uses_jinja:
        assert command[command.index("--fit") + 1] == "on"


def test_q8_adapter_rejects_cross_model_payload_without_starting_runtime(monkeypatch):
    monkeypatch.setattr(
        adapter.subprocess, "Popen",
        lambda *_args, **_kwargs: pytest.fail("Runtime must not start"),
    )
    with pytest.raises(GpuStageError) as exc:
        adapter.infer_q8(
            _payload("nanbeige4_3_33b"), model_id="ornith_1_5_35b_a3b",
        )
    assert exc.value.code == "GPU_STAGE_PAYLOAD_INVALID"


def test_q8_adapter_fails_closed_on_weights_mismatch_without_starting_runtime(monkeypatch):
    monkeypatch.setattr(
        adapter, "load_profile",
        lambda _path: load_profile(ROOT / "models" / "nanbeige_q8.preflight.json"),
    )
    monkeypatch.setattr(
        adapter, "verify_local_weights",
        lambda *_args: (_ for _ in ()).throw(ValueError("Untrusted download error")),
    )
    monkeypatch.setattr(
        adapter.subprocess, "Popen",
        lambda *_args, **_kwargs: pytest.fail("Runtime must not start"),
    )
    with pytest.raises(GpuStageError) as exc:
        adapter.infer_q8(
            _payload("nanbeige4_3_33b"), model_id="nanbeige4_3_33b",
        )
    assert exc.value.code == "GPU_STAGE_WEIGHTS_VERIFY"
    assert "Untrusted" not in str(exc.value)


def test_engine_options_are_validated_and_applied(monkeypatch):
    from multi_model_llm_text_ai_inference.engines.llama_cpp_profiles import (
        ProfileError, build_llama_server_command, llama_options,
    )
    profile = load_profile(ROOT / "models/ornith_q8.preflight.json")
    for key, value in (("CONTEXT_SIZE", "8192"), ("GPU_LAYERS", "auto"), ("THREADS", "6"),
                       ("BATCH_SIZE", "256"), ("UBATCH_SIZE", "64")):
        monkeypatch.setenv("LLM_TEXT_ORNITH_" + key, value)
    command = build_llama_server_command(profile, binary="llama-server",
                                         weights_path=profile.filename, **llama_options("ORNITH"))
    for flag, value in (("--ctx-size", "8192"), ("--n-gpu-layers", "auto"),
                        ("--threads", "6"), ("--batch-size", "256"), ("--ubatch-size", "64")):
        assert command[command.index(flag) + 1] == value
    monkeypatch.setenv("LLM_TEXT_ORNITH_UBATCH_SIZE", "512")
    with pytest.raises(ProfileError):
        llama_options("ORNITH")
    monkeypatch.setenv("LLM_TEXT_NANBEIGE_CONTEXT_SIZE", "32768")
    with pytest.raises(ProfileError):
        llama_options("NANBEIGE", context_size=16384, gpu_layers="auto")


def test_gpu_identity_is_observed_not_assumed(monkeypatch):
    from multi_model_llm_text_ai_inference.engines import llama_cpp
    monkeypatch.setenv("LLM_TEXT_MUSE_GPU", "L40S")
    monkeypatch.setattr(llama_cpp.subprocess, "check_output",
                        lambda *args, **kwargs: "NVIDIA H100 80GB HBM3\n")
    assert llama_cpp.observed_gpu_name() == "H100 80GB HBM3"
    monkeypatch.setattr(llama_cpp.subprocess, "check_output", lambda *a, **k: "")
    assert llama_cpp.observed_gpu_name() is None
    monkeypatch.setattr(llama_cpp.subprocess, "check_output", lambda *a, **k: "NVIDIA L40S\nNVIDIA L40S\n")
    assert llama_cpp.observed_gpu_name() is None
    def unavailable(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(llama_cpp.subprocess, "check_output", unavailable)
    assert llama_cpp.observed_gpu_name() is None
