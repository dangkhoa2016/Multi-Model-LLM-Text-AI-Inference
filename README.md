# Multi-Model LLM Text AI Inference

[![CPU/PostgreSQL CI](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml)
[![Source version](https://img.shields.io/badge/version-1.0.0-orange)](VERSION)
[![MIT License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![CPU mock default](https://img.shields.io/badge/inference-CPU%20mock-6A5ACD)
[![Docs EN/VI](https://img.shields.io/badge/docs-EN%20%7C%20VI-2ea44f)](docs/README.md)

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](README.vi.md)

This README describes the current checkout. The [`v1.0.0` tag](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/tree/v1.0.0) pins the versioned snapshot.

Self-hosted, CPU-first FastAPI gateway for LLM text generation across multiple private model backends, with structured query/report API contracts validated in synthetic CPU mock mode. **Current private GPU inference supports text-only `general_chat`, not native structured JSON-schema output.** It provides authenticated, client-scoped asynchronous jobs, shared PostgreSQL persistence, idempotency and safe recovery. Rails financial reporting is one example integration, not a prerequisite or the only intended use.

[Run with curl](#quickstart-with-curl) · [Test the GPU API in Jupyter](#jupyter-notebook)

The gateway returns synthetic CPU mock results by default, with no GPU or model weights required. As of November 22, 2026, **four primary model backends and two optional Q8_0 variants** had completed private L40S GPU end-to-end (E2E) inference. This proves deployment and non-mock generation, not output quality, throughput under load or a cost SLA. See the [qualification matrix](docs/QUALIFICATION_MATRIX.md) and [usage policy](docs/USAGE_POLICY.md).

## At a glance

- **Default:** local CPU mock with SQLite; no cloud credentials or GPU.
- **Private inference:** select an explicitly configured GPU mode; one shared PostgreSQL database for job state.
- **Six accepted configurations:** four primary models, plus optional Ornith/Nanbeige Q8_0.
- **Authenticated inference:** no application-imposed job, daily GPU or pending-run quotas; security and provider limits remain.
- **Evidence:** [GPU qualification](docs/QUALIFICATION_MATRIX.md), [latest release](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0), [usage policy](docs/USAGE_POLICY.md).


## Quickstart with curl

At the checkout root, use Bash, Python 3.11+ and curl. This starts a local SQLite-backed CPU mock. Installing the package can require internet access. Requests stay on localhost.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .

(
  set -e
  export LLM_TEXT_MODE=mock
  export LLM_TEXT_DATABASE_URL='sqlite:///./llm_text_local.sqlite3'
  export LLM_TEXT_OWNER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  API_BASE='http://127.0.0.1:8000'

  if curl -s --max-time 1 -o /dev/null "$API_BASE/health"; then
    printf '%s\n' 'Port 8000 is already in use.' >&2
    exit 1
  fi

  llm-text-gateway &
  gateway_pid=$!
  trap 'kill "$gateway_pid" 2>/dev/null || true; wait "$gateway_pid" 2>/dev/null || true' EXIT
  for attempt in $(seq 1 30); do
    if curl -fsS --max-time 1 "$API_BASE/health" >/dev/null 2>&1; then break; fi
    kill -0 "$gateway_pid"
    sleep 1
  done
  curl -fsS "$API_BASE/health"
  printf '\n'

  REQUEST_ID="$(python -c 'import uuid; print(uuid.uuid4())')"
  IDEMPOTENCY_KEY="$(python -c 'import uuid; print(uuid.uuid4())')"
  curl --fail-with-body -sS -w '\nPOST HTTP %{http_code}\n' \
    -X POST "$API_BASE/v1/jobs/generations" \
    -H "Authorization: Bearer $LLM_TEXT_OWNER_TOKEN" \
    -H 'Content-Type: application/json' \
    -H "Idempotency-Key: $IDEMPOTENCY_KEY" \
    --data "{\"request_id\":\"$REQUEST_ID\",\"model\":\"finance_assistant\",\"purpose\":\"general_chat\",\"messages\":[{\"role\":\"user\",\"content\":\"Hello\"}]}"
  curl --fail-with-body -sS -w '\nGET HTTP %{http_code}\n' \
    "$API_BASE/v1/jobs/by-request/$REQUEST_ID" \
    -H "Authorization: Bearer $LLM_TEXT_OWNER_TOKEN"
)
```

Expect POST `202` and GET `200` with the same `job_id`, `status=completed` and `result.synthetic=true`. Use a fresh request ID and idempotency key for a new job. An identical replay returns `200` with the existing job. After a lost POST response, retrieve the job with the same token and request ID. The script stops the gateway when it exits.

## Jupyter notebook

Open the [GPU API inference notebook](notebooks/gpu_api_comparison.ipynb) in Jupyter, Colab or Kaggle. For local Jupyter with Python 3.11+, install `python -m pip install -e '.[notebook]'` from the repository root, then launch `jupyter lab`. Choose **Run All** with the default settings to preview the plan without gateway URLs or credentials. Set a new `COMPARISON_RUN_ID` in the notebook when you intentionally begin a fresh experiment or change the deployed weights/runtime; keep it unchanged to resume an uncertain job in the same kernel. After a kernel restart, use the **GET-only saved-request lookup**: set `RUN_SAVED_REQUEST_LOOKUP = True`, `SAVED_REQUEST_ID` and `SAVED_MODEL_ID` in the **first configuration cell**, with the original HTTPS gateway and same client token. Keep `RUN_LIVE_INFERENCE = False`; the two modes are mutually exclusive, and lookup never submits a new job (even after HTTP 404).

For live inference, configure the HTTPS URLs and Bearer tokens of **your own deployed private GPU gateways**, select the desired model IDs, then explicitly set `RUN_LIVE_INFERENCE = True`. The safe default preview makes no network calls; the default live selection would submit one task to Qwen, Ornith Q6_K and Nanbeige Q6_K sequentially. Muse Q8_0 and the two Q8_0 alternatives are selectable in the notebook. **No application-imposed daily GPU reservation or authenticated job quota exists.** Real GPU usage incurs provider charges; the runtime and hardware still impose practical limits.

The notebook sends **sequential `POST /v1/jobs/generations` requests** to private GPU modes. It does not use `POST /v1/jobs/benchmarks`, which currently runs **CPU synthetic mock only** and returns `422` for private GPU modes. See [Benchmark methodology](docs/BENCHMARK.md).

## System boundaries

```text
Trusted application/client (Rails optional)
   └── HTTPS → FastAPI CPU gateway
                 ├── public GET /, /health, /v1/models
                 ├── Bearer auth + client-scoped job ownership
                 ├── PostgreSQL (SQLite only for local CPU setup)
                 ├── job idempotency + model registry
                 └── CPU synthetic mock: Gateway-local default or opt-in Modal CPU worker (no GPU)

Private GPU inference (explicit opt-in; independent on-demand workers):
Qwen UD-IQ4_XS (Strata); Ornith Q6_K or optional Q8_0 (llama.cpp);
Nanbeige Q6_K or optional Q8_0 (llama.cpp); Muse Q8_0 (llama.cpp).
```


## Security and operations

The self-contained **English/Vietnamese landing page** now introduces the architecture, candidate models and API workflow, without external scripts or inference side effects. Public endpoints `/`, `/health` and `/v1/models` remain CPU-only; model detail, jobs and owner metrics require Bearer authentication.

**Terms:** *Idempotency* reuses a job for an identical request; *fencing* binds each execution attempt to a unique claim token; a client-token *digest* is a one-way SHA-256 value, never the original token.

The gateway adds **pre-auth per-peer/per-process request ceilings**, three-strike token lockout, owner/client digest collision checks, security headers, bounded privacy-safe HTTP metrics and optional access audit. `GET /v1/ops/metrics` is owner-only and reports HTTP status groups, route categories, rejection reasons and latency summaries. HTTP counters and auth guards are **process-local**; this is not shared rate limiting across replicas.

For a controlled credential change, use the **offline, dry-run-first token rotation helper** at `scripts/deployment/rotate_api_tokens.py`; see [Token rotation](docs/TOKEN_ROTATION.md). Named-client keys support staged digest overlap and finalization while preserving job ownership. The helper edits only an operator-selected private `0600` `.env` file; provider-managed Secret updates, gateway restarts and acceptance checks remain manual. Owner rotation is not zero-downtime.

## Model catalog and L40S validation

| ID | Upstream candidate | Initial quant | Status |
|---|---|---|---|
| `qwen3p8_flash_next` | [Unsloth Qwen3.8-Flash-Next GGUF](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF) | `UD-IQ4_XS` | private L40S E2E PASS; Strata selector `UD-IQ4_XS-v31` |
| `ornith_1_5_35b_a3b` | [Ornith-1.5-35B-A3B GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q6_K` | private L40S E2E PASS |
| `nanbeige4_3_33b` | [Nanbeige4.3-33B GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q6_K` | private L40S E2E PASS |
| `muse_glimmer_30b` | [Muse-Glimmer-30B GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF) | `Q8_0` | private L40S E2E PASS; opt-in default catalog |
| `ornith_1_5_35b_a3b_q8` | [Ornith-1.5-35B-A3B GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q8_0` | **Optional Q8 variant**; private L40S E2E PASS; Q6_K remains default |
| `nanbeige4_3_33b_q8` | [Nanbeige4.3-33B GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q8_0` | **Optional Q8 variant**; private L40S E2E PASS; Q6_K remains default |

Public `GET /v1/models` lists only **three non-optional IDs**: Qwen, Ornith Q6_K and Nanbeige Q6_K. Muse and the optional Ornith/Nanbeige Q8_0 variants are omitted. Authenticated model detail is available for the optional model that matches the active private GPU mode. See [API contract](docs/API_CONTRACT.md).

Aliases `finance_assistant`, `query_planner` and `report_analyst` are examples, not quality rankings. All four model backends have completed private L40S E2E runs, but throughput under load, quality, real billing and production readiness remain unverified. Qwen uses four verified Unsloth GGUF shards (`UD-IQ4_XS`), Strata v3.1 selector `UD-IQ4_XS-v31`, and L40S with a 96 GiB host RAM limit. See the [model catalog](docs/MODEL_CATALOG.md).

## API overview

| Method | Route | Access |
|---|---|---|
| `GET` | `/` | Public bilingual HTML |
| `GET` | `/health` | Public CPU liveness |
| `GET` | `/v1/models` | Public metadata |
| `GET` | `/v1/models/{model_id}` | Bearer |
| `POST` | `/v1/jobs/generations` | Bearer |
| `POST` | `/v1/jobs/benchmarks` | Bearer, `opt_in=true`. GPU modes return `422` |
| `GET` | `/v1/jobs/{job_id}` | Bearer, owning client only |
| `GET` | `/v1/jobs/by-request/{request_id}` | Bearer, owning client only |
| `POST` | `/v1/jobs/{job_id}/runs/{run_id}/retry` | Owning client's Bearer token, latest confirmed-failed run. GPU modes return `409` |
| `GET` | `/v1/ops/metrics` | Owner Bearer only |

For query planning, `purpose=query_planning` requires `response_format={"type":"json_schema","schema_id":"finance_query_plan_v1"}` and explicit `context` with `today`, `timezone`, `locale`. Strict amount boundaries distinguish `>` from `>=`; any proposed plan must be revalidated inside Rails and resolved to its workspace. **Current GPU scope:** The query/report schemas are validated by the gateway in the **synthetic CPU mock** (not real model output). Private GPU modes currently support **`purpose=general_chat` with `response_format.type=text` only**; `query_planning/json_schema` is rejected with HTTP 422. Native structured finance-plan inference on GPU is not yet supported.

Supported `model_config`: `temperature`, `top_p`, `max_output_tokens`, `stop`. The CPU mock benchmark contract additionally accepts `model_configs` to override shared settings per selected model; this does not execute a GPU benchmark. Invalid/unsupported options return 422. The model-detail route exposes their constraints. No backend-native constrained decoding, tool calls or reasoning controls have been verified; the mock ignores generation options. CPU mock jobs do not persist or return `stop` values, though these values still affect idempotency.

### Optional integration example: Rails financial reporting

Financial safety boundary: Rails authenticates users/workspaces, resolves Tags inside the current workspace, applies reviewed ActiveRecord filters, handles corrections and determines effective confirmed transactions (`effective_confirmed`) using its business rules, and computes monetary totals with BigDecimal. The LLM can **propose** query/report plans and narrate authoritative aggregations, but it cannot issue arbitrary SQL, update ledgers or connect to Rails' database. Unverified OCR data is not authoritative.

## Operational guarantees and limitations

This CPU-first gateway includes Bearer authentication, hashed per-client keys, input validation, local **pre-auth** traffic protection, scoped jobs, durable idempotency and claim fencing. Legacy quota-window records can remain in PostgreSQL but no longer reject authenticated inference. Private GPU modes for Qwen, Ornith Q6_K/Q8_0, Nanbeige Q6_K/Q8_0 and Muse Q8_0 completed E2E tests with shared PostgreSQL; `LLM_TEXT_MODE=mock` starts no GPU. The results leave distributed Redis rate limits, actual USD budgets, remote lease/heartbeat recovery, production multi-replica acceptance, Rails production integration and model output quality unverified. No public GPU ingress is deployed. Never use mock output for financial decisions.

Production PostgreSQL requires a versioned Alembic migration with a private `LLM_TEXT_MIGRATION_DATABASE_URL`; SQLite is a single-process local development fallback. `modal_app.py` mounts separate CPU authentication/database Secrets. A controlled deployment verified the CPU Gateway and one opt-in remote CPU mock worker call, including a durable Modal call ID and idempotent recovery; the Gateway has been returned to `mock`. This limited synthetic acceptance is not a production ingress or GPU benchmark. See [Deployment](docs/DEPLOYMENT.md), [Security](docs/SECURITY.md), [Async reliability](docs/ASYNC_RELIABILITY.md) and [Token rotation](docs/TOKEN_ROTATION.md).

## Documentation

[API contract](docs/API_CONTRACT.md) · [Architecture](docs/ARCHITECTURE.md) · [Model catalog](docs/MODEL_CATALOG.md) · [No-quota usage policy](docs/USAGE_POLICY.md) · [Muse Q8 acceptance](docs/MUSE_Q8_PREFLIGHT.md) · [Q8 candidates](docs/Q8_CANDIDATES.md) · [Qualification matrix](docs/QUALIFICATION_MATRIX.md) · [Model configuration](docs/MODEL_CONFIGURATION.md) · [Finance plans](docs/FINANCE_QUERY_PLANS.md) · [Client integration](docs/CLIENT_INTEGRATION.md) · [Operations](docs/OPERATIONS.md) · [Benchmark](docs/BENCHMARK.md) · [Acceptance](docs/ACCEPTANCE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md)

The version badge is static; CI verifies it matches `VERSION` and `pyproject.toml` on each revision. The [evidence index](docs/EVIDENCE_INDEX.md) lists the source snapshot for tag `v1.0.0`, the historical CI run SHA and how to find CI for a particular revision. The MIT license covers the project source. Upstream weights and runtimes have [separate terms](models/THIRD_PARTY_NOTICES.md).

**Project intent:** self-hosted text inference and a reproducible example for people deploying their own private instances. This is not a hosted public API, financial-advice product or commercial multi-tenant billing system.

[Documentation guide](docs/README.md) · [MIT license notes](LICENSE-NOTES.md) · [Candidate model licenses](models/LICENSES.md)
