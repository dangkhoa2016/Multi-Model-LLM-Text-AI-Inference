# Multi-Model LLM Text AI Inference

**English** | [Tiếng Việt](README.vi.md)

A model-agnostic, CPU-first inference gateway for language generation and reasoning services. It exposes a stable FastAPI contract, model aliases, strict structured-output schemas and owner-scoped, idempotent jobs. Designed to integrate with Rails without giving an LLM database credentials or the authority to compute financial totals.

**Scope of this source:** a working, testable **CPU-only foundation** with synthetic mock results. No L40S GPU was started; no checkpoint was downloaded, loaded, validated or benchmarked. A catalog entry is **not** proof of GPU readiness. The current version marker is `1.0.0`, but no GitHub release/tag has been created.

## System boundaries

```text
Rails or trusted client
   └── HTTPS → FastAPI CPU gateway
                 ├── public GET /, /health, /v1/models
                 ├── Bearer auth + client-scoped job ownership
                 ├── PostgreSQL (SQLite only for local CPU setup)
                 ├── job idempotency + model registry
                 └── CPU synthetic mock engine (no GPU)

Future, separately approved: Qwen Strata / Ornith GGUF / Nanbeige GGUF
                         as independent on-demand GPU workers.
```

Financial safety boundary: Rails authenticates users/workspaces, resolves Tags inside the current workspace and computes confirmed reports using its existing business rules. The LLM can **propose** query/report plans and narrate authoritative aggregations, but it cannot issue arbitrary SQL, update ledgers or connect to Rails' database. Unverified OCR data is not authoritative.

## Quickstart — safe, offline, no GPU

Requirements: Python 3.11+, a private test token and localhost. No Modal account is necessary.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'

export LLM_TEXT_MODE=mock
export LLM_TEXT_DATABASE_URL='sqlite:///./llm_text_local.sqlite3'
export LLM_TEXT_OWNER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"

pytest -q
llm-text-gateway
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/), [health](http://127.0.0.1:8000/health) or [model catalog](http://127.0.0.1:8000/v1/models) in the locally running service. The landing page supports `?lang=vi`. Protected inference/job routes require a Bearer token; do not share that token in browser pages, screenshots, notebooks or issues.

## Security and operations

The self-contained **English/Vietnamese landing page** now introduces the architecture, candidate models and API workflow, without external scripts or inference side effects. Public endpoints `/`, `/health` and `/v1/models` remain CPU-only; model detail, jobs and owner metrics require Bearer authentication.

The gateway adds **pre-auth per-peer/per-process request ceilings**, three-strike token lockout, owner/client digest collision checks, security headers, bounded privacy-safe HTTP metrics and optional access audit. `GET /v1/ops/metrics` is owner-only and reports HTTP status groups, route categories, rejection reasons and latency summaries. HTTP counters and auth guards are **process-local**; this is not shared rate limiting across replicas.

For a controlled credential change, use the **offline, dry-run-first token rotation helper** at `scripts/deployment/rotate_api_tokens.py`; see [Token rotation](docs/TOKEN_ROTATION.md). Named-client keys support staged digest overlap and finalization while preserving job ownership. The helper edits only an operator-selected private `0600` `.env` file; provider-managed Secret updates, gateway restarts and acceptance checks remain manual. Owner rotation is not zero-downtime.

## Initial candidate models

| ID | Upstream candidate | Initial quant | Status |
|---|---|---|---|
| `qwen3p8_flash_next` | Qwen3.8-Flash-Next via Strata guide | `UD-IQ4_XS` | configured, unverified |
| `ornith_1_5_35b_a3b` | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `Q6_K` | configured, unverified |
| `nanbeige4_3_33b` | `CVLTAI/Nanbeige4.3-33B-GGUF` | `Q6_K` | configured, unverified |
| `muse_glimmer_30b` | `meta-models/Muse-Glimmer-30B-GGUF` | `Q4_K_M` | optional, disabled |

Example aliases are `finance_assistant`, `query_planner`, and `report_analyst`. They are **developer placeholders**, not rankings based on model quality. Before any real GPU use, check each weight's license, pinned SHA, runtime compatibility, memory limits and benchmark evidence. Qwen's proposed experiment is **L40S 48 GB with hard 96 GiB RAM**, starting with `UD-IQ4_XS` and never silently increasing RAM.

## API overview

| Method | Route | Access |
|---|---|---|
| `GET` | `/` | Public bilingual HTML |
| `GET` | `/health` | Public CPU liveness |
| `GET` | `/v1/models` | Public metadata |
| `GET` | `/v1/models/{model_id}` | Bearer |
| `POST` | `/v1/jobs/generations` | Bearer |
| `POST` | `/v1/jobs/benchmarks` | Bearer, `opt_in=true` |
| `GET` | `/v1/jobs/{job_id}` | Bearer, owning client only |
| `GET` | `/v1/jobs/by-request/{request_id}` | Bearer, owning client only |
| `GET` | `/v1/ops/metrics` | Owner Bearer only |

Example: submit one **synthetic** CPU job. Use a new UUID for each genuinely new request, and reuse the same UUID on retries.

```bash
export API_BASE='http://127.0.0.1:8000'
export REQUEST_ID="$(python -c 'import uuid; print(uuid.uuid4())')"
curl -sS -X POST "$API_BASE/v1/jobs/generations" \
  -H "Authorization: Bearer $LLM_TEXT_OWNER_TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: sample-generation-001' \
  --data "{\"request_id\":\"$REQUEST_ID\",\"model\":\"finance_assistant\",\"purpose\":\"general_chat\",\"messages\":[{\"role\":\"user\",\"content\":\"Hello\"}]}"
```

A new job returns HTTP 202 with its `Location`; identical replay returns 200 and the same `job_id`. If the POST acknowledgement is lost, call `GET /v1/jobs/by-request/{request_id}` with the **same client's** credentials. The mock result explicitly contains `mock=true`, `synthetic=true` and is **not a real model answer**. Unmeasured telemetry (tokens, latency, CPU/GPU peak, cost) is `null`.

For query planning, `purpose=query_planning` requires `response_format={"type":"json_schema","schema_id":"finance_query_plan_v1"}` and explicit `context` with `today`, `timezone`, `locale`. Strict amount boundaries distinguish `>` from `>=`; any proposed plan must be revalidated inside Rails and resolved to its workspace.

Supported `model_config`: `temperature`, `top_p`, `max_output_tokens`, `stop`. Invalid/unsupported options return 422. The model-detail route exposes their constraints. No backend-native constrained decoding, tool calls or reasoning controls have been verified; the mock ignores generation options.

## Operational guarantees and limitations

This CPU foundation enforces Bearer authentication, hashed per-client keys, bounded body sizes, process-local lockout, local pre-auth rate limiting, privacy-safe metrics, optional access audit, owner-scoped jobs, durable idempotency and strict finance planning schemas. It implements durable CPU quota windows, run attempt fencing, confirmed-failure retry and operator dry-run reconciliation/retention. It does **not yet** implement GPU workers, remote lease/heartbeat recovery, distributed Redis rate limits, GPU cost quotas, model manifest verification, prompt encryption/retention, Modal acceptance or production Rails integration. Default to `LLM_TEXT_MODE=mock`; the optional `modal-cpu-mock` mode only starts a separate CPU synthetic worker when explicitly enabled by the operator. All GPU modes fail startup. Never use mock output for financial decisions.

Production PostgreSQL requires a versioned Alembic migration with a private `LLM_TEXT_MIGRATION_DATABASE_URL`; SQLite is a single-process local development fallback. `modal_app.py` mounts separate CPU authentication/database Secrets, but has not been deployed or verified. See [Deployment](docs/DEPLOYMENT.md), [Security](docs/SECURITY.md), [Async reliability](docs/ASYNC_RELIABILITY.md) and [Token rotation](docs/TOKEN_ROTATION.md).

## Documentation

[API contract](docs/API_CONTRACT.md) · [Architecture](docs/ARCHITECTURE.md) · [Model catalog](docs/MODEL_CATALOG.md) · [Model configuration](docs/MODEL_CONFIGURATION.md) · [Finance plans](docs/FINANCE_QUERY_PLANS.md) · [Client integration](docs/CLIENT_INTEGRATION.md) · [Operations](docs/OPERATIONS.md) · [Benchmark](docs/BENCHMARK.md) · [Acceptance](docs/ACCEPTANCE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md)

[CPU demo notebook](notebooks/cpu_api_demo.ipynb) defaults to **no live POST, no benchmark and no network GET**. CI defines CPU plus PostgreSQL cross-process tests; GitHub Actions has not run because the target repository has not been created. The original source is MIT licensed; upstream model weights and runtimes have **separate** licenses ([third-party notices](models/THIRD_PARTY_NOTICES.md)).

**Project intent:** self-hosted source for an independent text inference API. This is not a hosted public API, financial advice product or production multi-tenant billing system.
