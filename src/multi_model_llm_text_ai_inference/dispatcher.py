"""Fail-closed CPU or explicitly authorized, single-model GPU dispatch."""
from __future__ import annotations

from .jobs import JobStore

MODAL_APP_NAME = "Multi-Model-LLM-Text-AI-Inference"
MODAL_CPU_MOCK_WORKER = "llm_text_cpu_mock_job_worker"

# The isolated P1 environment owns verified Q6_K weights. It has no public
# inference endpoint and is never selected by the default CPU gateway.
GPU_APP_NAME = "multi-model-llm-text-ornith-q6k-p2"
GPU_WORKER_NAME = "llm_text_ornith_gpu_worker"

# Candidate Nanbeige P2 is isolated from Ornith's proven environment/weights.
# The target must be provisioned independently. No automatic deployments.
NANBEIGE_GPU_APP_NAME = "multi-model-llm-text-nanbeige-q6k-p2"
NANBEIGE_GPU_WORKER_NAME = "llm_text_nanbeige_gpu_worker"
QWEN_GPU_APP_NAME = "multi-model-llm-text-qwen-strata-p2"
QWEN_GPU_WORKER_NAME = "llm_text_qwen_gpu_worker"
MUSE_GPU_APP_NAME = "multi-model-llm-text-muse-q8-p2"
MUSE_GPU_WORKER_NAME = "llm_text_muse_gpu_worker"
ORNITH_Q8_GPU_APP_NAME = "multi-model-llm-text-ornith-q8-p2"
ORNITH_Q8_GPU_WORKER_NAME = "llm_text_ornith_q8_gpu_worker"
NANBEIGE_Q8_GPU_APP_NAME = "multi-model-llm-text-nanbeige-q8-p2"
NANBEIGE_Q8_GPU_WORKER_NAME = "llm_text_nanbeige_q8_gpu_worker"
GPU_MODELS = {
    "modal-gpu-ornith": "ornith_1_5_35b_a3b",
    "modal-gpu-nanbeige": "nanbeige4_3_33b",
    "modal-gpu-qwen": "qwen3p8_flash_next",
    "modal-gpu-muse": "muse_glimmer_30b",
    "modal-gpu-ornith-q8": "ornith_1_5_35b_a3b_q8",
    "modal-gpu-nanbeige-q8": "nanbeige4_3_33b_q8",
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
    model_id: str = "ornith_1_5_35b_a3b",
) -> bool:
    """Validate model identity and request type without usage or token ceilings."""
    from pydantic import ValidationError
    from .schemas import GenerationRequest, Purpose
    from .registry import resolve_model

    try:
        model = GenerationRequest.model_validate(payload)
        return bool(
            model.purpose == Purpose.general_chat
            and model.response_format.type == "text"
            and model_id in GPU_MODELS.values()
            and resolve_model(model.model, allowed_optional_id=model_id).model_id == model_id
        )
    except (ValidationError, ValueError, KeyError, TypeError):
        return False


def dispatch(store: JobStore, job_id: str, mode: str, *, payload: dict | None = None) -> None:
    if mode == "mock":
        store.mock_dispatch(job_id)
        return
    if mode not in ("modal-cpu-mock", *GPU_MODES):
        raise RuntimeError("Unsupported dispatcher mode")

    environment = None
    if mode in GPU_MODES:
        settings = store.settings
        if settings is None:
            raise RuntimeError("Private GPU dispatch requires gateway settings")
        allowed = (
            (mode == "modal-gpu-ornith" and settings.gpu_ornith_enabled)
            or (mode == "modal-gpu-nanbeige" and settings.gpu_nanbeige_enabled)
            or (mode == "modal-gpu-qwen" and settings.mode == mode)
            or (mode == "modal-gpu-muse" and settings.mode == mode)
            or (mode in {"modal-gpu-ornith-q8", "modal-gpu-nanbeige-q8"} and settings.mode == mode)
        )
        if not allowed or not validate_gpu_payload(
            payload, model_id=GPU_MODELS[mode],
        ):
            raise RuntimeError("Private GPU dispatch requires an approved request")
        environment = settings.gpu_worker_environment
        if not environment:
            raise RuntimeError("Private GPU dispatch requires LLM_TEXT_GPU_WORKER_ENVIRONMENT")

    # Import Modal only on the remote path; no public GET starts provider SDK.
    import modal

    for run_id in store.queued_run_ids(job_id):
        token = store.claim_run(run_id, expected_job_id=job_id)
        if not token:
            continue
        try:
            if mode == "modal-cpu-mock":
                worker = modal.Function.from_name(MODAL_APP_NAME, MODAL_CPU_MOCK_WORKER)
                call = worker.spawn(run_id, token)
            else:
                app_name, worker_name = _GPU_WORKERS[mode]
                worker = modal.Function.from_name(
                    app_name, worker_name, environment_name=environment,
                )
                # The payload is ephemeral provider-call input, NOT PostgreSQL
                # data. Modal's own execution-data retention must be reviewed.
                call = worker.spawn(run_id, token, payload)
            store.record_provider_call(run_id, token, getattr(call, "object_id", None))
        except Exception:
            # Provider acknowledgement might have been lost after acceptance.
            # Never spawn the same claimed attempt again without reconciliation.
            store.mark_run(
                run_id, token, status="dispatch_uncertain",
                error_code=("GPU_DISPATCH_OUTCOME_UNKNOWN" if mode in GPU_MODES
                            else "CPU_DISPATCH_OUTCOME_UNKNOWN"),
            )
