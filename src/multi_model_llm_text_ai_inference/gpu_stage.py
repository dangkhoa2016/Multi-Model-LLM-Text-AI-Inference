"""One-shot private GPU execution with strict durable fencing.

No prompt text, secret, or provider request is logged or persisted here.
Modal may still retain invocation arguments under its own platform policies.
"""
from __future__ import annotations

from collections.abc import Callable

from .jobs import JobStore

GPU_UNKNOWN_ERROR = "GPU_EXECUTION_OUTCOME_UNKNOWN"
# Fixed codes only: never persist prompts, provider messages or traceback text.
GPU_STAGE_ERRORS = frozenset({
    "GPU_STAGE_PAYLOAD_INVALID", "GPU_STAGE_WEIGHTS_VERIFY",
    "GPU_STAGE_SERVER_BINARY", "GPU_STAGE_SERVER_START",
    "GPU_STAGE_SERVER_READY", "GPU_STAGE_INFERENCE_HTTP",
    "GPU_STAGE_RESPONSE_PARSE", "GPU_STAGE_GPU_METRICS",
    "GPU_STAGE_RESPONSE_OVERSIZE", "GPU_STAGE_RESPONSE_JSON_INVALID",
    "GPU_STAGE_RESPONSE_CHOICES_INVALID", "GPU_STAGE_RESPONSE_CONTENT_EMPTY",
    "GPU_STAGE_RESPONSE_CONTENT_INVALID", "GPU_STAGE_RESPONSE_USAGE_INVALID",
    "GPU_STAGE_RESPONSE_EMPTY_NULL_LENGTH_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_NULL_LENGTH_NO_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_NULL_STOP_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_NULL_STOP_NO_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_NULL_OTHER_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_NULL_OTHER_NO_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_BLANK_LENGTH_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_BLANK_LENGTH_NO_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_BLANK_STOP_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_BLANK_STOP_NO_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_BLANK_OTHER_REASONING",
    "GPU_STAGE_RESPONSE_EMPTY_BLANK_OTHER_NO_REASONING",
    "GPU_STAGE_RESULT_INVALID", "GPU_STAGE_RESULT_PERSIST",
})


class GpuStageError(RuntimeError):
    """Fixed-code diagnostic channel with no untrusted text."""

    def __init__(self, code: str):
        if code not in GPU_STAGE_ERRORS:
            raise ValueError("Unrecognized GPU stage code")
        self.code = code
        super().__init__(code)


def execute_fenced_gpu_run(
    store: JobStore,
    run_id: str,
    claim_token: str,
    payload: dict,
    infer: Callable[[dict], tuple[dict, dict]],
    *, expected_model_id: str = "ornith_1_5_35b_a3b",
) -> bool:
    """Verify a full ephemeral payload, atomically start, infer once and finish.

    No retries under ambiguous outcomes; stale runs require operator review.
    """
    if not store.verify_gpu_claim(
        run_id, claim_token, payload, expected_model_id=expected_model_id,
    ):
        return False
    if not store.start_run(run_id, claim_token):
        return False
    failure_code = GPU_UNKNOWN_ERROR
    try:
        result, metrics = infer(payload)
        if metrics.get("mock") is not False or result.get("type") != "text":
            raise GpuStageError("GPU_STAGE_RESULT_INVALID")
        if not isinstance(result.get("text"), str) or not result["text"].strip():
            raise GpuStageError("GPU_STAGE_RESULT_INVALID")
        failure_code = "GPU_STAGE_RESULT_PERSIST"
        return store.finish_run(run_id, claim_token, result, metrics)
    except GpuStageError as exc:
        failure_code = exc.code
    except Exception:
        # Provider exceptions may contain prompts or response bodies.
        # Preserve an opaque code rather than propagating that text.
        pass
    # Provider may have executed before the client noticed an error.
    # Keep durable capacity allocated and NEVER auto-replay.
    store.mark_run(
        run_id, claim_token, status="execution_uncertain",
        error_code=failure_code,
    )
    return False
