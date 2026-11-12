"""Never invent measurements: unavailable values remain null."""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any, cast


def _duration(value: object) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        number = float(cast(int | float, value))
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def llama_slot_metrics(timings: object) -> dict[str, Any]:
    """Native slot timings from llama.cpp b12464/b12282 terminal responses.

    Prompt interval ends at first sampled token; generation interval spans
    first to last sampled token. The first token costs no decode step.
    Never substitute API usage (which includes cached prompt tokens).
    """
    if not isinstance(timings, dict):
        return {}
    out: dict[str, Any] = {}
    prompt_n = timings.get("prompt_n")
    prompt_ms = _duration(timings.get("prompt_ms"))
    generated = timings.get("predicted_n")
    decode_ms = _duration(timings.get("predicted_ms"))
    if type(prompt_n) is int and 0 <= prompt_n <= 2**53 - 1:
        out["prefill_tokens"] = prompt_n
        if prompt_ms is not None:
            out["prefill_ms"] = prompt_ms
            if prompt_n > 0 and prompt_ms > 0:
                rate = _duration(prompt_n * 1000 / prompt_ms)
                if rate is not None:
                    out["reading_tokens_per_s"] = rate
    if type(generated) is int and 0 < generated <= 2**53 - 1:
        out["decode_steps"] = generated - 1
        if "prefill_ms" in out:
            out["engine_ttft_ms"] = out["prefill_ms"]
        if generated > 1 and decode_ms is not None and decode_ms > 0:
            out["decode_ms"] = decode_ms
            rate = _duration((generated - 1) * 1000 / decode_ms)
            tpot = _duration(decode_ms / (generated - 1))
            if rate is not None:
                out["decode_tokens_per_s"] = rate
            if tpot is not None:
                out["engine_tpot_ms"] = tpot
    return out



def strata_request_metrics(timings: object) -> dict[str, Any]:
    """Strata 0.2.17 native request timings, NOT llama.cpp step semantics.

    predicted_n is API output; the provider's rate uses native generated
    tokens (including thinking), not that API count. Preserve the rate
    rather than attempting to reconstruct the unavailable native numerator.
    Prefill is read time, not first-token latency. Decode may span segments.
    """
    if not isinstance(timings, dict):
        return {}
    out: dict[str, Any] = {}
    count = timings.get("prompt_n")
    prefill = _duration(timings.get("prompt_ms"))
    if type(count) is int and 0 <= count <= 2**53 - 1:
        out["prefill_tokens"] = count
        if prefill is not None:
            out["prefill_ms"] = prefill
            rate = _duration(timings.get("prompt_per_second"))
            if count > 0 and prefill > 0 and rate is not None and rate > 0:
                out["reading_tokens_per_s"] = rate
    generated = timings.get("predicted_n")
    decode = _duration(timings.get("predicted_ms"))
    if type(generated) is int and generated > 1 and decode is not None and decode > 0:
        out["decode_ms"] = decode
        rate = _duration(timings.get("predicted_per_second"))
        if rate is not None and rate > 0:
            out["decode_tokens_per_s"] = rate
    return out


def postgres_lifecycle_metrics(
    created: datetime, started: datetime | None, finished: datetime,
) -> dict[str, Any]:
    """Single first-attempt job, one PostgreSQL server wall clock.

    Boundaries: acceptance stamp, fenced worker start, completion stamp.
    Excludes final commit/polling and is not a Modal scheduler-only queue.
    Never use naive, mixed-provenance or reversed timestamps.
    """
    if started is None or any(
        value.tzinfo is None or value.utcoffset() is None
        for value in (created, started, finished)
    ):
        return {}
    if not created <= started <= finished:
        return {}
    return {
        "total_ms": (finished - created).total_seconds() * 1000,
        "queue_ms": (started - created).total_seconds() * 1000,
        "lifecycle_clock": "postgresql",
    }


def empty_metrics() -> dict:
    return {
        "queue_ms": None, "cold_start_ms": None, "load_ms": None,
        "prefill_ms": None, "decode_ms": None, "total_ms": None,
        "input_tokens": None, "output_tokens": None,
        "peak_gpu_memory_mib": None, "peak_cpu_memory_mib": None,
        "gpu_utilization_percent": None, "estimated_cost_usd": None,
    }
