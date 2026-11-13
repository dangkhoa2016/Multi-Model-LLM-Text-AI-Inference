"""Fail-closed CPU or explicitly authorized, single-model GPU dispatch."""
from __future__ import annotations

from .jobs import JobStore

MODAL_APP_NAME = "multi-model-llm-text-ai-inference"
MODAL_CPU_MOCK_WORKER = "llm_text_cpu_mock_job_worker"

# The existing private weights Volume holds verified Q8_0 weights. It has no
# public inference endpoint and is never selected by the default CPU gateway.
GPU_APP_NAME = "multi-model-llm-text-ornith"
GPU_WORKER_NAME = "llm_text_ornith_gpu_worker"

# The private Nanbeige worker is isolated from Ornith's proven weights.
# Its existing resources must be approved separately. No automatic deployment.
NANBEIGE_GPU_APP_NAME = "multi-model-llm-text-nanbeige"
NANBEIGE_GPU_WORKER_NAME = "llm_text_nanbeige_gpu_worker"
QWEN_GPU_APP_NAME = "multi-model-llm-text-qwen"
QWEN_GPU_WORKER_NAME = "llm_text_qwen_gpu_worker"
MUSE_GPU_APP_NAME = "multi-model-llm-text-muse"
MUSE_GPU_WORKER_NAME = "llm_text_muse_gpu_worker"
ORNITH_Q8_GPU_APP_NAME = "multi-model-llm-text-ornith"
ORNITH_Q8_GPU_WORKER_NAME = "llm_text_ornith_gpu_worker"
NANBEIGE_Q8_GPU_APP_NAME = "multi-model-llm-text-nanbeige"
NANBEIGE_Q8_GPU_WORKER_NAME = "llm_text_nanbeige_gpu_worker"
GPU_MODELS = {
    "modal-gpu-ornith": "ornith_1_5_35b_a3b",
    "modal-gpu-nanbeige": "nanbeige4_3_33b",
    "modal-gpu-qwen": "qwen3p8_flash_next",
    "modal-gpu-muse": "muse_glimmer_30b",
    "modal-gpu-ornith-q8": "ornith_1_5_35b_a3b",
    "modal-gpu-nanbeige-q8": "nanbeige4_3_33b",
}
GPU_MODES = frozenset(GPU_MODELS)
_GPU_WORKERS = {
    "modal-gpu-ornith": (GPU_APP_NAME, GPU_WORKER_NAME),
    "modal-gpu-nanbeige": (NANBEIGE_GPU_APP_NAME, NANBEIGE_GPU_WORKER_NAME),
    "modal-gpu-qwen": (QWEN_GPU_APP_NAME, QWEN_GPU_WORKER_NAME),
    "modal-gpu-muse": (MUSE_GPU_APP_NAME, MUSE_GPU_WORKER_NAME),
    "modal-gpu-ornith-q8": (ORNITH_Q8_GPU_APP_NAME, ORNITH_Q8_GPU_WORKER_NAME),
    "modal-gpu-nanbeige-q8": (NANBEIGE_Q8_GPU_APP_NAME, NANBEIGE_Q8_GPU_WORKER_NAME),
}


def validate_gpu_payload(
    payload: dict | None, *,
    model_id: str = "ornith_1_5_35b_a3b", execution_mode: str | None = None,
) -> bool:
    """Validate model identity and request type without usage or token ceilings."""
    from pydantic import ValidationError
    from .schemas import GenerationRequest, Purpose
    from .registry import resolve_model
    from .native_protocol import supports_structured_request

    try:
        model = GenerationRequest.model_validate(payload)
        return bool(
            ((model.purpose == Purpose.general_chat and model.response_format.type == "text")
             or supports_structured_request(model, execution_mode))
            and model_id in GPU_MODELS.values()
            and resolve_model(model.model, allowed_optional_id=model_id).model_id == model_id
        )
    except (ValidationError, ValueError, KeyError, TypeError):
        return False


def dispatch(store: JobStore, job_id: str, mode: str, *, payload: dict | None = None) -> None:
    """Dispatch each durable route once; gateway mode is not a worker selector."""
    for run_id in store.queued_run_ids(job_id):
        route = store.route_for_run(run_id)
        if route is None:
            raise RuntimeError("Missing or invalid durable execution route")
        if route.execution_mode == "mock":
            store.mock_dispatch_run(run_id, expected_job_id=job_id)
            continue
        gpu = route.execution_mode in GPU_MODES
        if gpu:
            settings = store.settings
            if (settings is None or settings.resolve_route(route.model_id) != route
                    or not validate_gpu_payload(payload, model_id=route.model_id,
                                                execution_mode=route.execution_mode)):
                raise RuntimeError("Private GPU dispatch requires an approved request")
        elif route.execution_mode != "modal-cpu-mock":
            raise RuntimeError("Unsupported dispatcher mode")
        if route.worker_app is None or route.worker_function is None:
            raise RuntimeError("Missing durable worker binding")
        import modal
        token = store.claim_run(run_id, expected_job_id=job_id, expected_route=route)
        if not token:
            continue
        try:
            if gpu:
                worker = modal.Function.from_name(
                    route.worker_app, route.worker_function, environment_name=route.worker_environment)
                call = worker.spawn(run_id, token, payload)
            else:
                worker = modal.Function.from_name(route.worker_app, route.worker_function)
                call = worker.spawn(run_id, token)
            store.record_provider_call(run_id, token, getattr(call, "object_id", None))
        except Exception:
            store.mark_run(run_id, token, status="dispatch_uncertain",
                           error_code=("GPU_DISPATCH_OUTCOME_UNKNOWN" if gpu
                                       else "CPU_DISPATCH_OUTCOME_UNKNOWN"))
