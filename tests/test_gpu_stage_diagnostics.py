"""Offline privacy-safe GPU stage diagnostics; never allocates a GPU."""

import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import (
    Base, Run, make_engine, make_session_factory,
)
from multi_model_llm_text_ai_inference.dispatcher import (
    GPU_APP_NAME, GPU_WORKER_NAME,
)
from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run
from multi_model_llm_text_ai_inference.jobs import JobStore

OWNER = "private-gpu-stage-diagnostics-token-12345678"


def payload():
    return {
        "request_id": str(uuid4()), "model": "finance_assistant",
        "purpose": "general_chat",
        "messages": [{"role": "user", "content": "synthetic-stage-unit-test"}],
        "response_format": {"type": "text"},
        "model_config": {"temperature": 0, "max_output_tokens": 48},
    }


@pytest.fixture
def gpu(monkeypatch):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(
        gpu_worker_environment="ornith-diagnostics",
        owner_token=OWNER, mode="modal-gpu-ornith", gpu_ornith_enabled=True,
        max_outstanding_jobs_per_client=1, max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5, max_model_runs_per_day_per_client=5,
    )
    store = JobStore(make_session_factory(engine), settings)
    calls = []

    def from_name(app, name, *, environment_name):
        assert (app, name, environment_name) == (
            GPU_APP_NAME, GPU_WORKER_NAME, settings.gpu_worker_environment,
        )

        def spawn(run_id, token, request):
            calls.append((run_id, token, request))
            return SimpleNamespace(object_id="fake-stage-gpu")
        return SimpleNamespace(spawn=spawn)

    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        Function=SimpleNamespace(from_name=from_name)))
    with TestClient(create_api(settings, store=store)) as client:
        yield client, store, calls
    engine.dispose()


def post(client, body):
    return client.post(
        "/v1/jobs/generations",
        headers={"Authorization": f"Bearer {OWNER}"}, json=body,
    )


def test_gpu_stage_diagnostic_codes_are_allowlisted():
    from multi_model_llm_text_ai_inference.gpu_stage import (
        GPU_STAGE_ERRORS, GpuStageError,
    )
    assert len(GPU_STAGE_ERRORS) == 28
    for code in GPU_STAGE_ERRORS:
        assert str(GpuStageError(code)) == code
        assert len(code) <= 64
    with pytest.raises(ValueError, match="Unrecognized"):
        GpuStageError("UNTRUSTED_REQUEST_BODY_with_private_details")


def test_gpu_stage_error_persists_fixed_code_without_exception_text(gpu):
    from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError
    client, store, calls = gpu
    created = post(client, payload()).json()
    run_id, claim, normalized = calls[0]
    sentinel = "private-test-exception-content-must-not-be-stored"

    def failed(_):
        try:
            raise RuntimeError(sentinel)
        except RuntimeError:
            raise GpuStageError("GPU_STAGE_WEIGHTS_VERIFY") from None

    assert not execute_fenced_gpu_run(store, run_id, claim, normalized, failed)
    with store.session_factory() as session:
        run = session.get(Run, run_id)
        assert run.status == "execution_uncertain"
        assert run.error_code == "GPU_STAGE_WEIGHTS_VERIFY"
        assert run.result_json is None and run.metrics_json is None
        assert sentinel not in str(run.__dict__)
    assert store.get("owner", created["job_id"])["status"] == "execution_uncertain"
    assert not execute_fenced_gpu_run(
        store, run_id, claim, normalized,
        lambda _: pytest.fail("Must never replay a failed GPU run"),
    )


def test_gpu_result_persist_failure_is_uncertain_with_fixed_code(gpu, monkeypatch):
    client, store, calls = gpu
    assert post(client, payload()).status_code == 202
    run_id, claim, normalized = calls[0]

    def database_error(*_args):
        raise RuntimeError("secret database error body")

    monkeypatch.setattr(store, "finish_run", database_error)
    assert not execute_fenced_gpu_run(
        store, run_id, claim, normalized,
        lambda _: ({"type": "text", "text": "READY"}, {"mock": False}),
    )
    with store.session_factory() as session:
        run = session.get(Run, run_id)
        assert run.error_code == "GPU_STAGE_RESULT_PERSIST"
        assert run.status == "execution_uncertain"
        assert run.result_json is None


@pytest.mark.parametrize(("failure_stage", "expected_code"), [
    ("weights", "GPU_STAGE_WEIGHTS_VERIFY"),
    ("binary", "GPU_STAGE_SERVER_BINARY"),
    ("spawn", "GPU_STAGE_SERVER_START"),
    ("readiness", "GPU_STAGE_SERVER_READY"),
    ("http", "GPU_STAGE_INFERENCE_HTTP"),
    ("response", "GPU_STAGE_RESPONSE_JSON_INVALID"),
    ("metrics", "GPU_STAGE_GPU_METRICS"),
])
def test_llama_cpp_stage_diagnostics_never_expose_raw_errors(
    monkeypatch, failure_stage, expected_code,
):
    import json
    from multi_model_llm_text_ai_inference.engines import llama_cpp
    from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError

    sentinel = "secret-synthetic-prompt-cannot-be-logged"

    def crash(*_args, **_kwargs):
        raise RuntimeError(sentinel)

    class FakeProcess:
        def poll(self):
            return 1 if failure_stage == "readiness" else None

        def terminate(self):
            pass

        def wait(self, timeout=10):
            return 0

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _size):
            if failure_stage == "response":
                return b"bad-json"
            return json.dumps({
                "choices": [{"message": {"content": "READY"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 6, "completion_tokens": 1},
            }).encode()

    monkeypatch.setattr(llama_cpp, "_verify_weights", (
        crash if failure_stage == "weights" else lambda _path: None
    ))
    monkeypatch.setattr(llama_cpp, "_server_binary", (
        crash if failure_stage == "binary" else lambda: "/fake/llama-server"
    ))
    monkeypatch.setattr(llama_cpp.subprocess, "Popen", (
        crash if failure_stage == "spawn" else lambda *_a, **_k: FakeProcess()
    ))

    def fake_urlopen(target, timeout):
        if isinstance(target, str):
            return FakeResponse()
        if failure_stage == "http":
            return crash()
        return FakeResponse()

    monkeypatch.setattr(llama_cpp.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(llama_cpp, "_observed_vram", (
        crash if failure_stage == "metrics" else lambda: 1024
    ))
    with pytest.raises(GpuStageError) as exc:
        llama_cpp.infer_ornith(payload())
    assert exc.value.code == expected_code
    assert sentinel not in str(exc.value)


def test_llama_cpp_rejects_invalid_payload_before_loading_weights(monkeypatch):
    from multi_model_llm_text_ai_inference.engines import llama_cpp
    from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError

    def no_weights(_):
        pytest.fail("Do not touch model weight files for invalid payload")

    monkeypatch.setattr(llama_cpp, "_verify_weights", no_weights)
    with pytest.raises(GpuStageError) as exc:
        llama_cpp.infer_ornith({"invalid": "synthetic"})
    assert exc.value.code == "GPU_STAGE_PAYLOAD_INVALID"


@pytest.mark.parametrize(("body", "expected_code"), [
    (b"not valid json PRIVATE_SENTINEL", "GPU_STAGE_RESPONSE_JSON_INVALID"),
    (b"\\xff\\xfe", "GPU_STAGE_RESPONSE_JSON_INVALID"),
    (b"[]", "GPU_STAGE_RESPONSE_CHOICES_INVALID"),
    (b"{}", "GPU_STAGE_RESPONSE_CHOICES_INVALID"),
    (b'{"choices":[]}', "GPU_STAGE_RESPONSE_CHOICES_INVALID"),
    (b'{"choices":[null]}', "GPU_STAGE_RESPONSE_CHOICES_INVALID"),
    (b'{"choices":[{}]}', "GPU_STAGE_RESPONSE_CHOICES_INVALID"),
    (b'{"choices":[{"message":null}]}', "GPU_STAGE_RESPONSE_CHOICES_INVALID"),
    (b'{"choices":[{"message":{"content":null}}]}',
     "GPU_STAGE_RESPONSE_EMPTY_NULL_OTHER_NO_REASONING"),
    (b'{"choices":[{"message":{"content":"   "}}]}',
     "GPU_STAGE_RESPONSE_EMPTY_BLANK_OTHER_NO_REASONING"),
    (b'{"choices":[{"message":{"content":[1]}}]}',
     "GPU_STAGE_RESPONSE_CONTENT_INVALID"),
    (b'{"choices":[{"message":{"content":"READY"}}],"usage":{"prompt_tokens":-1}}',
     "GPU_STAGE_RESPONSE_USAGE_INVALID"),
    (b'{"choices":[{"message":{"content":"READY"}}],"usage":{"completion_tokens":"oops"}}',
     "GPU_STAGE_RESPONSE_USAGE_INVALID"),
    (b'{"choices":[{"message":{"content":"READY"}}],"usage":{"prompt_tokens":true}}',
     "GPU_STAGE_RESPONSE_USAGE_INVALID"),
    (b'{"choices":[{"message":{"content":"READY"}}],"usage":[]}',
     "GPU_STAGE_RESPONSE_USAGE_INVALID"),
])
def test_llama_cpp_parser_fixed_subcodes(body, expected_code, capsys):
    from multi_model_llm_text_ai_inference.engines.llama_cpp import (
        _parse_chat_completion_response,
    )
    from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError

    with pytest.raises(GpuStageError) as exc:
        _parse_chat_completion_response(body)
    assert exc.value.code == expected_code
    assert str(exc.value) == expected_code
    captured = capsys.readouterr()
    assert not captured.out and not captured.err
    assert "PRIVATE_SENTINEL" not in str(exc.value)


def test_llama_cpp_parser_accepts_long_generated_text_without_app_cap():
    import json
    from multi_model_llm_text_ai_inference.engines.llama_cpp import (
        _parse_chat_completion_response,
    )
    text = "x" * 100_000
    raw = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
    result, _, _ = _parse_chat_completion_response(raw)
    assert result["text"] == text


def test_llama_cpp_parser_still_rejects_invalid_long_json():
    from multi_model_llm_text_ai_inference.engines.llama_cpp import (
        _parse_chat_completion_response,
    )
    from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError
    with pytest.raises(GpuStageError) as exc:
        _parse_chat_completion_response(b"X" * 65537)
    assert exc.value.code == "GPU_STAGE_RESPONSE_JSON_INVALID"


def test_llama_cpp_parser_valid_and_missing_usage():
    import json
    from multi_model_llm_text_ai_inference.engines.llama_cpp import (
        _parse_chat_completion_response,
    )

    body = json.dumps({
        "choices": [{"message": {"content": "READY"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": "7", "completion_tokens": 2},
    }).encode()
    result, prompt_tokens, output_tokens = _parse_chat_completion_response(body)
    assert result == {
        "type": "text", "text": "READY",
        "model": "ornith_1_5_35b_a3b", "finish_reason": "stop",
    }
    assert (prompt_tokens, output_tokens) == (7, 2)

    no_usage = b'{"choices":[{"message":{"content":"READY"}}]}'
    result, prompt_tokens, output_tokens = _parse_chat_completion_response(no_usage)
    assert result["text"] == "READY"
    assert (prompt_tokens, output_tokens) == (0, 0)


def test_llama_cpp_empty_content_does_not_use_reasoning_content():
    from multi_model_llm_text_ai_inference.engines.llama_cpp import (
        _parse_chat_completion_response,
    )
    from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError

    # Reasoning text must not be silently exposed as the user-visible answer.
    body = (b'{"choices":[{"message":{"content":null,'
            b'"reasoning_content":"SENSITIVE_INTERNAL_REASONING"}}]}')
    with pytest.raises(GpuStageError) as exc:
        _parse_chat_completion_response(body)
    assert exc.value.code == "GPU_STAGE_RESPONSE_EMPTY_NULL_OTHER_REASONING"
    assert "SENSITIVE_INTERNAL_REASONING" not in str(exc.value)
