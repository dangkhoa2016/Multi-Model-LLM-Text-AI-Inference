# Inference usage and capacity

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](USAGE_POLICY.vi.md)

## No application-imposed usage quotas

Authenticated generation requests have **no application-imposed job-per-minute, job-per-day, model-run-per-day, GPU-reservation-per-day, pending-job, or model-pending-run cap**. Authenticated job polling has no rate quota. HTTP in-flight tracking is metrics-only; no request is rejected merely because another authenticated job is running. Private GPU functions have no `max_containers=1` cap in current source.

The legacy environment settings `LLM_TEXT_MAX_JOBS_PER_MINUTE_PER_CLIENT`, `LLM_TEXT_MAX_JOBS_PER_DAY_PER_CLIENT`, `LLM_TEXT_MAX_MODEL_RUNS_PER_DAY_PER_CLIENT`, `LLM_TEXT_GPU_GLOBAL_DAILY_RESERVATIONS_LIMIT`, `LLM_TEXT_MAX_OUTSTANDING_JOBS_PER_CLIENT`, `LLM_TEXT_MAX_PENDING_RUNS_PER_MODEL`, `LLM_TEXT_MAX_JOB_POLLS_PER_MINUTE_PER_CLIENT`, `LLM_TEXT_MAX_INFLIGHT_REQUESTS`, and `LLM_TEXT_MAX_INFLIGHT_REQUESTS_PER_PEER` are accepted for backward compatibility but **do not control job admission**. Existing historical quota records may remain in PostgreSQL; no reset or database migration is required. Old deployed workers/gateways retain their old runtime code until redeployed.

## Required correctness and security remain

Authentication, invalid-token lockout, public/anonymous traffic protection, ownership isolation, idempotency, PostgreSQL transaction locks, atomic dispatch fencing, and non-replay of unknown GPU outcomes remain. They are **not a daily GPU spending quota**.

The text-inference gateway also imposes **no arbitrary prompt-length, message-count, maximum-output-token, request-body-size or generated-response-size ceiling**. The former 160-token, 2,000-character, fixed 2,048-context, 128-KiB HTTP-body and 64-KiB response restrictions have been removed. llama.cpp context 0 delegates to model metadata, while Strata chooses its runtime context. The requested output-token budget is passed through without an application maximum.

**Finite resources still apply.** Model context capacity, VRAM/RAM, deployment and transport timeouts, provider restrictions and Modal billing remain real constraints. Schema validation, authentication, idempotency and non-replay of uncertain executions still apply. Large requests can fail on hardware; infinite model capacity is not claimed.

Modal is responsible for actual GPU provisioning and metered charges. There is no application-enforced USD spending cap. Configure and monitor spending through the Modal account independently.

## Operational rollout

- Deploy the updated gateway and GPU worker source before expecting the new behavior in Modal; changing Git files does not change already deployed function snapshots.
- Check for uncertain runs before sending new requests; do not replay an uncertain claim.
- Run the full CPU regression suite and validate the selected GPU model with one real private E2E request before claiming acceptance.
- Do not create additional PostgreSQL databases, Modal Environments or Volumes just to change this policy.
