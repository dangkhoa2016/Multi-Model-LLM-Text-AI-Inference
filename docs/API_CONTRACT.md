# API contract — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](API_CONTRACT.vi.md)


The default `mock` mode returns synthetic CPU results. Private GPU modes support single-model text generation. The Nanbeige Q8 candidate also admits registered finance query plans through the job API. Public catalog entries describe configuration. See the [validation guide](VALIDATION.md) for deployment evidence and [deployment](DEPLOYMENT.md) for mode restrictions.

## Public routes

| Route | Meaning |
|---|---|
| `GET /?lang=en` or `?lang=vi` | Self-contained bilingual landing page |
| `GET /health` | Gateway liveness and version. GPU modes report `component=gpu_gateway`. `gpu_checked=false` |
| `GET /v1/models` | Canonical `modal`: models enabled by `LLM_TEXT_ENABLED_MODELS`; mock and legacy modes retain the three-ID compatibility catalog. Configuration only, not GPU readiness. |
| `GET /docs/api` | Read-only, static on-server API summary |

The server-side `LLM_TEXT_API_BEARER_TOKEN` is the owner credential. A client or notebook can use its own scoped Bearer token under the same local variable name; never grant owner privileges solely because of that name.

All other `/v1/*` routes require `Authorization: Bearer $LLM_TEXT_API_BEARER_TOKEN` or a per-client SHA-256-key-mapped token. `/v1/models/{model_id}` returns strict supported options metadata. `/v1/ops/metrics` is owner-only, without raw prompts or user data. Unknown clients receive 404 for other clients' jobs.

## Submit a generation (asynchronous API contract)

```bash
export API_BASE='http://127.0.0.1:8000'
# Read the token from a PRIVATE environment, not git or shell history.
export REQUEST_ID="$(python -c 'import uuid; print(uuid.uuid4())')"
export IDEMPOTENCY_KEY="$(python -c 'import uuid; print(uuid.uuid4())')"
curl -fsS -X POST "$API_BASE/v1/jobs/generations" \
  -H "Authorization: Bearer $LLM_TEXT_API_BEARER_TOKEN" \
  -H "Idempotency-Key: $IDEMPOTENCY_KEY" \
  -H 'Content-Type: application/json' \
  --data "{\"request_id\":\"$REQUEST_ID\",\"model\":\"finance_assistant\",\"purpose\":\"general_chat\",\"messages\":[{\"role\":\"user\",\"content\":\"Explain this mock API\"}]}"
```

A new submission returns HTTP 202 and `Location: /v1/jobs/<job_id>`; a matching replay returns 200 and **the same job ID**. A mismatch for the same request_id/idempotency key returns HTTP 409. `GET /v1/jobs/by-request/{request_id}` recovers the persisted job after an uncertain POST acknowledgment. A matching request is **never re-dispatched** because the caller retried the POST.

The mock may complete before the POST returns: job `status=completed`, `mock=true`, `result.type=mock`, `result.synthetic=true`. The response is **not** a genuine answer or validated finance plan. Every unmeasured timing/token/GPU metric is `null`.

## Planning payload (trusted Rails server only)

```json
{
  "request_id": "9d89c03e-b08b-4bb2-88f1-e0d65e5c29e7",
  "model": "nanbeige4_3_33b",
  "purpose": "query_planning",
  "messages": [
    {"role": "system", "content": "Return a validated query plan only."},
    {"role": "user", "content": "Show confirmed food expenses above VND 200,000 in October 2026."}
  ],
  "response_format": {"type": "json_schema", "schema_id": "finance_query_plan_v1"},
  "model_config": {"temperature": 0, "max_output_tokens": 512},
  "context": {"locale": "en", "today": "2026-11-15", "timezone": "Asia/Ho_Chi_Minh"}
}
```

`model_config` accepts `temperature` (0..2), `top_p` (0..1, exclusive at 0), positive `max_output_tokens`, and optional `stop` strings. Nanbeige Q8 accepts `finance_query_plan_v1` with `purpose=query_planning`, required date context, up to 512 output tokens, and an empty stop list. Successful jobs expose `result.type=json`, `result.schema_id`, and the validated object in `result.json`. Invalid or truncated output leaves the attempt in `execution_uncertain`. A scoped L40S functional test verified schema conformance and the tested semantic expectations; broader semantic generalization is not established. Unsupported fields fail with HTTP 422. The gateway imposes no message-count, prompt-character or HTTP body-size caps. Model context, VRAM/RAM and provider limits still apply. Date context is mandatory for `query_planning` and `report_narration`.

## Benchmark request

`POST /v1/jobs/benchmarks` requires an array of at least two `models` of **distinct resolved model IDs**, `opt_in=true`, and positive `max_gpu_seconds` without an application ceiling. The same `messages`, `purpose`, `response_format`, `model_config`, and `context` fields apply. Optional `model_configs` supplies per-selected-model overrides; only explicitly specified options override the shared configuration. Each run response contains `effective_model_config`, `attempt` and status metadata. In CPU mock mode, `stop` values are validated and affect idempotency, but are neither persisted nor returned in `effective_model_config`; that field holds only non-content controls. No real model consumes these values. The benchmark route runs deterministic CPU mocks and spends **zero GPU seconds**. In private GPU modes, this endpoint returns HTTP 422. There is no application GPU admission reservation or daily job quota. Never use mock results as ranking evidence.

## Status, recovery and failures

The CPU contract distinguishes `queued`, `dispatching`, `running`, `dispatch_uncertain`, `execution_uncertain`, `failed`, `completed` and parent `partial_failed`. Mock jobs normally finish as `completed`. An ambiguous dispatch must never be retried automatically. `POST /v1/jobs/{job_id}/runs/{run_id}/retry` accepts only the latest confirmed `failed` run in CPU modes. Unknown and completed outcomes are ineligible. GPU modes return HTTP 409 on this route. HTTP errors: 401 missing/invalid token, 404 missing or unauthorized object, 409 idempotency conflict, 422 schema/options, 429 lockout/admission with `Retry-After`. Token brute-force lockout is per ASGI peer, shared via Redis for hosted gateways: 3 failures/5 minutes trigger 15 minutes of lockout. See [Security](SECURITY.md) and [Async reliability](ARCHITECTURE.md#job-lifecycle-and-recovery).

Never render the model's result as trusted HTML or execute generated SQL, Ruby or tool commands. Use [Finance plans](FINANCE_QUERY_PLANS.md) and validate again inside Rails.

## Gateway protection and observability

Public/anonymous routes retain per-peer and deployment-wide rate protection (process-wide for offline mode), but valid authenticated inference is not rate-limited (defaults: 120/2,000 requests per minute). Auth lockout remains separate: three bad credentials in five minutes block the peer for 900 seconds. Rate responses use HTTP 429 and `Retry-After`; rejected sensitive responses include `Cache-Control: no-store` and security headers. The gateway does not use caller-controlled forwarding headers as peer identity.
A hosted gateway returns HTTP 503 with `Retry-After: 2` if the shared security backend is unavailable; it never falls back to a local limiter.

Owner-only `GET /v1/ops/metrics` exposes database job status counts plus bounded gateway-process HTTP statistics. Keys include `http_metrics_scope=gateway_process_only`, `http_requests_total`, `http_status_counts`, `route_counts`, `pre_route_rejection_reasons`, `http_latency_ms_mean`, `http_latency_ms_max`, `uptime_seconds`, and `audit_events_dropped`. Fixed route groups prevent arbitrary URLs/client identifiers from becoming metric labels. These are **not** cross-replica/global metrics and are reset when the gateway process restarts. See [Security](SECURITY.md) and [Operations](OPERATIONS.md).

Optional INFO-level, privacy-minimized access audit is enabled via `LLM_TEXT_ACCESS_AUDIT_ENABLED=1`; its event rate is bounded. The offline [token rotation helper](TOKEN_ROTATION.md) stages/finalizes per-client digests or replaces an owner token in a local private environment file; it does not change cloud Secrets or restart a deployment.

## Text Chat Completions

`POST /v1/chat/completions` shares generation jobs, authentication and client ownership with the job API. See [OpenCode integration and recovery](CLIENT_INTEGRATION.md#opencode-cli-and-text-chat-completions) for the format, supported options and timeout behavior.

## Opt-in PostgreSQL provisional live streaming

Provide `LLM_TEXT_LIVE_POSTGRESQL_DSN` in both the gateway and Nanbeige Q8 worker database secrets to enable provisional text streaming. Use a direct, session-capable PostgreSQL connection for LISTEN. Local deployments can install the `live` extra. `X-LLM-Text-Streaming: provisional-relay` identifies the relay path, and `X-LLM-Text-Streaming: buffered` identifies SSE produced after durable completion.
The listener and JobStore must share a database, checked by a temporary advisory
lock challenge. No schema change or separate service is required.
Notifications contain authenticated ciphertext bound to the running claim and
run ID. Provisional content is never written to the terminal result. The gateway
checks the committed text against the emitted prefix before sending a finish
chunk and [DONE]. A stream error contains no provider diagnostics; recover
using the authenticated Location. Disconnect closes the listener but does not
replay or cancel the durable job. No replay of missed provisional events.
Provisional deltas are coalesced into bounded batches (the first delta is
published immediately, later deltas flush at roughly 512 characters or a short
wall-clock window, and the tail is flushed before the terminal commit) so relay
round-trips do not dominate generation. The synchronous/stream deadline
defaults to 240 seconds (`LLM_TEXT_CHAT_WAIT_SECONDS`, 10–240) and the gateway
function timeout is aligned at 300 seconds.
The Nanbeige Q8 worker starts one pinned llama-server after the first valid claim and reuses it for subsequent requests on the same container. The transport accepts up to 16,384 total usage tokens and bounds inference to 480 seconds with a 60-second read timeout. Successful durable runs record `metrics.runtime_load_id`. The worker has zero minimum containers, a maximum of one container, and a 60-second scale-down window. Local PostgreSQL and synthetic-worker tests cover the relay. Functional tests observed three independent provider invocations sharing one loaded runtime and provisional content before durable completion. HTTPS text streaming was also verified. These scoped checks do not establish a production SLA.


Alternatively, explicitly set `LLM_TEXT_LIVE_FROM_DATABASE_URL=1` on both the gateway and Nanbeige worker when the durable runtime URL is verified to support direct sessions; never use a transaction pooler for this option.

## Optional inference telemetry

For new GPU jobs on the shared PostgreSQL schema, `total_ms` is acceptance to successful completion stamp; `queue_ms` is acceptance to fenced worker start (including dispatch/provider scheduling). Both use PostgreSQL `clock_timestamp()`, not host clocks, and exclude final commit and client polling. Historical jobs and CPU mock have no new lifecycle metrics. Missing or reversed timestamps remain unmeasured. This is a shared database wall clock, not a monotonic clock across database failover or clock adjustments.

Native timing fields are optional. llama.cpp b12464/b12282 reports slot prefill through first sampled token, processed prompt count (`prefill_tokens`), generation interval and post-first-token count (`decode_steps`). `reading_tokens_per_s` uses processed prompt tokens; `decode_tokens_per_s` uses generated tokens after the first. `engine_ttft_ms` is slot start to first sample and `engine_tpot_ms` is first-to-last generation interval divided by that post-first-token count. Strata reports native prompt-read/decode timing and rates; its native writing numerator can differ from API completion tokens, so the native rate is preserved, not recalculated. Strata decode steps and engine TTFT/TPOT are not available under the aligned native timing contract. Neither backend's engine timing is client latency, and sampled GPU memory is not peak. The fields are additive; absent values are not zero, no old measurements are backfilled, and CPU fixture tests do not establish live GPU coverage.

Runtime lifecycle fields are optional. `runtime_startup_seconds` measures subprocess launch to verified readiness, with zero on runtime reuse; it is not provider container cold start. `runtime_reused` describes engine reuse, not a cached answer. For the persistent SSE runtime, `inference_http_seconds` includes stream consumption and backpressure, excludes startup and identity checks, and is not directly interchangeable with buffered HTTP or native decode duration.
