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
    expected_worker_identity: tuple[str, str, str] | None = None,
) -> bool:
    """Verify a full ephemeral payload, atomically start, infer once and finish.

    No retries under ambiguous outcomes; stale runs require operator review.
    """
    if not store.verify_gpu_claim(
        run_id, claim_token, payload, expected_model_id=expected_model_id,
    ):
        return False
    route = store.route_for_run(run_id)
    if route is None or route.model_id != expected_model_id:
        return False
    if expected_worker_identity is not None and (
        route.worker_environment, route.worker_app, route.worker_function,
    ) != expected_worker_identity:
        return False
    # Independently check provider metadata when available.
    import os
    runtime_environment = os.environ.get("MODAL_ENVIRONMENT")
    if runtime_environment and route.worker_environment != runtime_environment:
        return False
    if not store.start_run(run_id, claim_token, expected_route=route):
        return False
    failure_code = GPU_UNKNOWN_ERROR
    try:
        result, metrics = infer(payload)
        structured = payload.get("response_format", {}).get("type") == "json_schema"
        if metrics.get("mock") is not False or result.get("type") != ("json" if structured else "text"):
            raise GpuStageError("GPU_STAGE_RESULT_INVALID")
        if not structured and (not isinstance(result.get("text"), str) or not result["text"].strip()):
            raise GpuStageError("GPU_STAGE_RESULT_INVALID")
        failure_code = "GPU_STAGE_RESULT_PERSIST"
        if store.finish_run(run_id, claim_token, result, metrics):
            return True
        # A rejected CAS is not successful persistence. Attempt the existing
        # fenced uncertainty transition; it cannot overwrite a terminal run.
        raise GpuStageError("GPU_STAGE_RESULT_PERSIST")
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


def execute_fenced_gpu_run_hosted(
    store: JobStore,
    run_id: str,
    claim_token: str,
    payload: dict,
    infer: Callable[[dict], tuple[dict, dict]],
    *,
    expected_model_id: str,
    expected_worker_app: str,
    expected_worker_function: str,
    expected_worker_environment: str | None,
) -> bool:
    """Require deployment-bound identity before any hosted inference."""
    if not all(
        isinstance(value, str) and value and value == value.strip()
        for value in (expected_worker_environment, expected_worker_app,
                      expected_worker_function)
    ):
        return False
    assert expected_worker_environment is not None
    return execute_fenced_gpu_run(
        store, run_id, claim_token, payload, infer,
        expected_model_id=expected_model_id,
        expected_worker_identity=(
            expected_worker_environment, expected_worker_app, expected_worker_function,
        ),
    )
