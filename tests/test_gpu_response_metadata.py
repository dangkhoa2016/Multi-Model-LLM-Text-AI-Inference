"""CPU-only coverage for allowlisted empty-content structural diagnostics."""
import json

import pytest

from multi_model_llm_text_ai_inference.engines.llama_cpp import (
    _parse_chat_completion_response,
)
from multi_model_llm_text_ai_inference.gpu_stage import GpuStageError


@pytest.mark.parametrize("content_kind", ["NULL", "BLANK"])
@pytest.mark.parametrize("finish", ["length", "stop", "unrecognized"])
@pytest.mark.parametrize("has_reasoning", [False, True])
def test_content_empty_with_fixed_metadata_codes(
    content_kind, finish, has_reasoning, capsys,
):
    synthetic_marker = "SYNTHETIC_TEST_VALUE_NOT_FOR_OUTPUT"
    msg = {"content": None if content_kind == "NULL" else "   "}
    if has_reasoning:
        msg["reasoning_content"] = synthetic_marker
    body = json.dumps({"choices": [{
        "message": msg,
        "finish_reason": finish,
    }]}).encode("utf-8")
    finish_code = finish.upper() if finish in ("length", "stop") else "OTHER"
    reasoning_code = "REASONING" if has_reasoning else "NO_REASONING"
    expected = f"GPU_STAGE_RESPONSE_EMPTY_{content_kind}_{finish_code}_{reasoning_code}"
    with pytest.raises(GpuStageError) as caught:
        _parse_chat_completion_response(body)
    assert caught.value.code == expected
    assert str(caught.value) == expected
    assert len(expected) <= 64
    assert synthetic_marker not in str(caught.value)
    output = capsys.readouterr()
    assert not output.out and not output.err


def test_non_string_reasoning_metadata_does_not_count_as_reasoning():
    body = json.dumps({"choices": [{
        "message": {"content": None, "reasoning_content": {"value": "NON_TEXT"}},
        "finish_reason": "length",
    }]}).encode("utf-8")
    with pytest.raises(GpuStageError) as caught:
        _parse_chat_completion_response(body)
    assert caught.value.code == "GPU_STAGE_RESPONSE_EMPTY_NULL_LENGTH_NO_REASONING"
    assert "NON_TEXT" not in str(caught.value)


def test_successful_text_is_unchanged_by_diagnostic_metadata():
    body = json.dumps({"choices": [{
        "message": {"content": "READY", "reasoning_content": "SYNTHETIC_VALUE"},
        "finish_reason": "stop",
    }], "usage": {"prompt_tokens": 9, "completion_tokens": 3}}).encode()
    response, prompt_count, completion_count = _parse_chat_completion_response(body)
    assert response["text"] == "READY"
    assert response["finish_reason"] == "stop"
    assert (prompt_count, completion_count) == (9, 3)
    assert "reasoning_content" not in response
