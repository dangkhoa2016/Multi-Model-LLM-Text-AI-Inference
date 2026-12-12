"""CPU synthetic fixtures; no generated GPU evidence."""
from datetime import datetime, timedelta, timezone

import pytest

from multi_model_llm_text_ai_inference.telemetry import (
    llama_slot_metrics, postgres_lifecycle_metrics, strata_request_metrics,
)


@pytest.mark.parametrize("parse", [llama_slot_metrics, strata_request_metrics])
@pytest.mark.parametrize("value", [None, [], False, 7, "native", {}])
def test_absent_timing(parse, value):
    assert parse(value) == {}


@pytest.mark.parametrize("value", [True, -1, float("nan"), float("inf"), "100", None])
def test_malformed_timing(value):
    data = {"prompt_n": 5, "prompt_ms": value, "predicted_n": 10,
            "predicted_ms": value, "prompt_per_second": 10, "predicted_per_second": 10}
    for parse in (llama_slot_metrics, strata_request_metrics):
        out = parse(data)
        for key in ("prefill_ms", "decode_ms", "engine_ttft_ms", "engine_tpot_ms",
                    "reading_tokens_per_s", "decode_tokens_per_s"):
            assert key not in out


def test_llama_exact_count_and_first_token_boundary():
    out = llama_slot_metrics({"cache_n": 100, "prompt_n": 5, "prompt_ms": 20,
                              "predicted_n": 11, "predicted_ms": 200})
    assert out == {"prefill_tokens": 5, "prefill_ms": 20, "reading_tokens_per_s": 250,
                   "decode_steps": 10, "engine_ttft_ms": 20, "decode_ms": 200,
                   "decode_tokens_per_s": 50, "engine_tpot_ms": 20}


def test_llama_single_token_has_no_decode_interval():
    out = llama_slot_metrics({"prompt_n": 0, "prompt_ms": 0,
                              "predicted_n": 1, "predicted_ms": 0.001})
    assert out == {"prefill_tokens": 0, "prefill_ms": 0,
                   "decode_steps": 0, "engine_ttft_ms": 0}


def test_strata_preserves_native_rate_not_api_token_count():
    timings = {"prompt_n": 10, "prompt_ms": 50, "prompt_per_second": 200,
               "predicted_n": 30, "predicted_ms": 500, "predicted_per_second": 75}
    assert strata_request_metrics(timings) == {
        "prefill_tokens": 10, "prefill_ms": 50, "reading_tokens_per_s": 200,
        "decode_ms": 500, "decode_tokens_per_s": 75,
    }
    timings["predicted_n"] = 1
    assert "decode_tokens_per_s" not in strata_request_metrics(timings)


def test_clock_order_timezone_and_missing():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    worker = start + timedelta(milliseconds=20)
    end = start + timedelta(milliseconds=180)
    assert postgres_lifecycle_metrics(start, worker, end) == {
        "total_ms": 180, "queue_ms": 20, "lifecycle_clock": "postgresql",
    }
    assert postgres_lifecycle_metrics(start, None, end) == {}
    assert postgres_lifecycle_metrics(start, end, worker) == {}
    assert postgres_lifecycle_metrics(start.replace(tzinfo=None), worker, end) == {}
