"""Fail-closed, opt-in CPU dispatchers. No GPU code or remote model engines."""
from __future__ import annotations

from .jobs import JobStore


MODAL_APP_NAME = "Multi-Model-LLM-Text-AI-Inference"
MODAL_CPU_MOCK_WORKER = "llm_text_cpu_mock_job_worker"


def dispatch(store: JobStore, job_id: str, mode: str) -> None:
    if mode == "mock":
        store.mock_dispatch(job_id)
        return
    if mode != "modal-cpu-mock":
        raise RuntimeError("Unsupported dispatcher; GPU execution is disabled")
    # Explicitly selected remote CPU dispatcher. Import Modal only in this
    # branch so localhost tests/health/models cannot initialize provider SDK.
    import modal

    for run_id in store.queued_run_ids(job_id):
        token = store.claim_run(run_id)
        if not token:
            continue
        try:
            worker = modal.Function.from_name(MODAL_APP_NAME, MODAL_CPU_MOCK_WORKER)
            call = worker.spawn(run_id, token)
            store.record_provider_call(run_id, token, getattr(call, "object_id", None))
        except Exception:
            # Spawn acknowledgement may have been lost after provider accepted
            # the call. Keep the claim and capacity; NEVER spawn again blindly.
            store.mark_run(run_id, token, status="dispatch_uncertain",
                           error_code="CPU_DISPATCH_OUTCOME_UNKNOWN")
