# GPU P2 — private Ornith gateway integration

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](GPU_ORNITH_P2.vi.md)

**Historical P2 acceptance record:** The five-per-day quota and single-job admission rules below describe the *former* 2026-11-17 acceptance policy, not the current source. The current inference gateway imposes no job/run/GPU daily or pending-work quotas. See [Inference usage policy](USAGE_POLICY.md). Already deployed snapshots remain unchanged until redeployed.

## Scope and evidence

This source supports **private GPU deployments**. Activating GPU mode requires explicit opt-in. Production operation requires separate validation.
P1 separately verified a single Ornith-1.5-35B-A3B Q6_K inference on Modal
L40S. P2 adds a **disabled-by-default** gateway integration for that model only.

- GPU app: `modal_gpu_ornith_p2.py` (no HTTP endpoint).
- Set `LLM_TEXT_GPU_WORKER_ENVIRONMENT` to the Modal environment that contains the Ornith worker.
- Weight Volume: `multi-model-llm-text-ornith-q6k-p1-weights`.
- HF revision: `12393612fd4f730ff5aadc23e9b8f9648aa49ceb`.
- Q6_K artifact SHA-256: `15d4658bbfc9c6034621729c15bbb50662c82b32a7ddd9624a1e545a74bdbb4b`.
- GPU image: `ghcr.io/ggml-org/llama.cpp@sha256:ae96e52f8b2106ea82bad786ee2d08bb9b0a8c93403df9c27ae1bf065a118089` (immutable OCI index digest, registry-verified for `linux/amd64`; runtime acceptance pending).

## Request and execution boundaries

1. Authenticated FastAPI receives a short, single Ornith general-chat request.
2. PostgreSQL stores request fingerprint, message digest, quotas and a unique
   fenced claim token, **not the raw input**.
3. The gateway explicitly calls the private Modal function with that claim and
   transient request payload. If acknowledgement is uncertain, it never spawns
   the same attempt again.
4. The worker verifies claim token, model and payload hash in PostgreSQL
   before transitioning to `running`. Invalid/replayed attempts do not load GPU.
5. llama.cpp listens **only on localhost** inside the worker; inference runs
   with 2048 context, at most 160 output tokens and one concurrent GPU worker.
6. The worker persists the text response, token usage and observed VRAM with
   `mock=false`. It does not log prompts.

**Privacy limitation:** Modal may retain function invocation arguments under
its platform policies, and generated text is stored in PostgreSQL without an
application-layer encryption/retention mechanism. Use **synthetic inputs only**.
Do not send credentials, customer prompts, transactions or personal finance
data. A model may repeat supplied text in its output.

## Private GPU configuration

The gateway remains CPU mock by default. GPU is enabled only with all of:
`LLM_TEXT_MODE=modal-gpu-ornith`,
`LLM_TEXT_GPU_ORNITH_ENABLED=1`,
`LLM_TEXT_MAX_OUTSTANDING_JOBS_PER_CLIENT=1`,
`LLM_TEXT_MAX_PENDING_RUNS_PER_MODEL=1`,
`LLM_TEXT_MAX_JOBS_PER_DAY_PER_CLIENT=5` and
`LLM_TEXT_MAX_MODEL_RUNS_PER_DAY_PER_CLIENT=5`.

The private GPU environment needs its **own private PostgreSQL Secret**, a
migrated isolated database and least-privilege credentials. Do not copy a
production database URL or reuse the CPU gateway's public ingress. Never deploy
before verifying these prerequisites. Keep the original `modal_app.py`
configuration and production infrastructure unchanged.

## Privacy-safe failure-stage diagnostics

GPU worker errors are persisted as **fixed allowlisted stage codes** in the
existing `runs.error_code` field. The codes describe *where* failure was
observed, not its underlying cause:

- `GPU_STAGE_PAYLOAD_INVALID`, `GPU_STAGE_WEIGHTS_VERIFY`,
  `GPU_STAGE_SERVER_BINARY`, `GPU_STAGE_SERVER_START`,
  `GPU_STAGE_SERVER_READY`, `GPU_STAGE_INFERENCE_HTTP`,
  `GPU_STAGE_RESPONSE_PARSE`, `GPU_STAGE_GPU_METRICS`,
  `GPU_STAGE_RESULT_INVALID` and `GPU_STAGE_RESULT_PERSIST`.
- Response parser subcodes: `GPU_STAGE_RESPONSE_OVERSIZE`,
  `GPU_STAGE_RESPONSE_JSON_INVALID`, `GPU_STAGE_RESPONSE_CHOICES_INVALID`,
  `GPU_STAGE_RESPONSE_CONTENT_EMPTY`, `GPU_STAGE_RESPONSE_CONTENT_INVALID`,
  `GPU_STAGE_RESPONSE_USAGE_INVALID`. The general
  `GPU_STAGE_RESPONSE_PARSE` remains a fallback for unexpected parser errors.
- Empty-content diagnostics additionally distinguish **NULL** versus **BLANK**,
  finish reason **LENGTH**, **STOP** or **OTHER**, and whether a nonempty
  text-type `reasoning_content` field is present, using twelve fixed codes
  like `GPU_STAGE_RESPONSE_EMPTY_NULL_LENGTH_REASONING`. This metadata is
  derived only from allowlisted categories; reasoning text, provider body,
  arbitrary finish reason and raw prompt are never stored.
  Old `GPU_STAGE_RESPONSE_CONTENT_EMPTY` remains available for compatibility.
- Unexpected non-stage errors still use `GPU_EXECUTION_OUTCOME_UNKNOWN`.

The application does **not** persist exception messages, stack traces, raw
prompts, provider HTTP bodies or llama.cpp stdout/stderr. A fixed code is not
proof of a particular CUDA, driver or model fault. Preserve `execution_uncertain`
and never auto-replay; investigate a new, explicitly authorized attempt only.

Two previous isolated GPU P2 synthetic attempts returned `False` and
remained `execution_uncertain`: the first reported
`GPU_EXECUTION_OUTCOME_UNKNOWN`, while the second, on an isolated diagnostic
database, reported `GPU_STAGE_RESPONSE_PARSE`. These fixed response subcodes
are **CPU-tested only**; they do not retroactively identify either earlier
failure. Neither attempt is evidence of successful GPU end-to-end inference.
Do not replay either request. A short output-token limit causing empty
`message.content` is a hypothesis, **not** an established cause.

The third isolated synthetic GPU P2 attempt returned `False` with
`GPU_STAGE_RESPONSE_CONTENT_EMPTY` on an isolated database after a 24-output-
token request. This shows the parser found no usable user-facing text; it does
**not** confirm whether the model used its budget for reasoning. The new
structural codes are CPU-tested only until another isolated GPU test.

## GPU P2 acceptance review (CPU-first)

**Historical token contract (2026-11-17):** The generic request schema defaults to 512 output tokens,
while this private GPU gateway admits only 1–160. An omitted
`model_config` is therefore rejected with HTTP 422; it is never silently
lowered to 160. The one completed real-GPU synthetic request explicitly used
160 and generated 67 output tokens. Earlier 24-token requests did not produce
usable text. The former acceptance plan recommended explicitly requesting 160 for its
synthetic validation runs. This was not a general production policy and is
not a maximum in the current gateway.

**Historical admission:** The former P2 acceptance configuration allowed one pending Ornith model run globally, one outstanding job per client, and at most five daily jobs/model runs per client. These application ceilings have since been removed. PostgreSQL locks
and fencing protect concurrent submissions and idempotent replay; ownership
is client-scoped. Under that former admission policy, an uncertain run continued to occupy its pending slot. These checks
do not qualify concurrent live GPU inference throughput.

**Historical billing observation:** No verified USD provider charges or global GPU spend
ceiling are enforced here. Quotas are per client, not a cross-client monetary
budget. The one pending-run limit bounds concurrency, not total daily spend.
Check Modal billing and provider-side budgets before a multi-client workload.

### Historical global GPU admission reservations (PostgreSQL, former policy)

Historical GPU P2 previously reserved one global **UTC-day admission unit** per newly accepted
single-model run, across **all clients and all gateway processes sharing the
same PostgreSQL database**. Both the default and hard upper bound are **5
reserved runs per UTC day**; `LLM_TEXT_GPU_GLOBAL_DAILY_RESERVATIONS_LIMIT`
may be set to 1–5. Admission atomically locks an internal reserved
`ClientQuota` row and increments `UsageWindow` scope `gpu_daily_reservations`
inside the same transaction as per-client quotas, model capacity and job
creation. Rollbacks and rejected requests do not charge; idempotent replay
does not charge again. Accepted requests are conservatively counted even if
Modal dispatch subsequently fails; do not refund or replay uncertain jobs.

`GET /v1/ops/metrics` (owner-only) exposes used, limit and remaining global
admission reservations, explicitly labeled **accepted request reservations,
not provider-billed calls**. The cap is scoped to a shared database; separate
deployment databases, external Modal invocations, other apps and other workspaces
are **not** covered. This is not a monetary limit. All replicas must share
the intended database and must not bypass the authenticated gateway.

### Modal billing reconciliation (read-only, not a hard USD cap)

To inspect the provider-reported monthly environment metered cost, use:

```bash
python scripts/operations/gpu_billing_audit.py \
  --environment "$LLM_TEXT_GPU_WORKER_ENVIRONMENT" \
  --month 2026-11
```

Optionally pass `--warn-usd <threshold>` for an operator warning and exit code
3 if the reported monthly environment metered cost reaches the threshold.
This script never starts GPU, never writes billing state, and does **not**
enforce spending limits or prove the final invoice. Monthly environment totals
may include other apps, CPU, memory and storage and **cannot** be attributed
to a particular synthetic run. If the provider CLI is unavailable, it returns
an explicit unavailable result (exit code 2), never a fabricated $0 value.

Configure and verify a **Workspace Budget** in Modal's Usage and Billing
settings. Modal also supports **Environment Budgets on Team/Enterprise** from
the Environments page. Verify current plan eligibility and budget enforcement
semantics in Modal; do not assume a configured warning is a zero-overshoot
hard stop. See [Modal billing CLI](https://modal.com/docs/cli/latest/billing),
[environment billing CLI](https://modal.com/docs/cli/latest/environment),
and [environment budget announcement](https://modal.com/changelog/workspaces-can-now-set-environment-budgets).

## Acceptance gates

Run `PYTHONPATH=src python -m pytest -q tests/test_gpu_stage.py` and the
full CPU suite, lint, schema checks and PostgreSQL live tests against a separate
test database. Then verify one synthetic end-to-end call, wrong-tenant isolation,
parallel claims, idempotency, quota rejection, uncertain outcome, shutdown,
and billing. GPU retries are rejected because the request payload is not
retained; clients must explicitly submit a new authorized request.

**Historical acceptance status (2026-11-17):** One isolated 160-token GPU P2 synthetic request completed with durable result/metrics. Earlier uncertain runs remain preserved. Gateway admission is CPU-tested; full billing, GPU concurrency and production readiness remain unaccepted.
