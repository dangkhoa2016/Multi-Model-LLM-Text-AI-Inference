# API contract — English

[Tiếng Việt](API_CONTRACT.vi.md) · [README](../README.md)

All endpoints operate on the **CPU-only mock** in this foundation. Nothing invokes model weights or GPU. The catalog is configuration metadata, **not** a readiness guarantee. Create your own deployment and credentials; no shared endpoint is provided.

## Public routes

| Route | Meaning |
|---|---|
| `GET /?lang=en` or `?lang=vi` | Self-contained bilingual landing page |
| `GET /health` | CPU gateway liveness/version; `gpu_checked=false` |
| `GET /v1/models` | Three configured model IDs, alias map, public capabilities |
| `GET /docs/api` | Read-only, static on-server API summary |

All other `/v1/*` routes require `Authorization: Bearer $LLM_TEXT_OWNER_TOKEN` or a per-client SHA-256-key-mapped token. `/v1/models/{model_id}` returns strict supported options metadata. `/v1/ops/metrics` is owner-only, without raw prompts or user data. Unknown clients receive 404 for other clients' jobs.

## Submit a generation (asynchronous API contract)

```bash
export API_BASE='http://127.0.0.1:8000'
# Read the token from a PRIVATE environment, not git or shell history.
export REQUEST_ID="$(python -c 'import uuid; print(uuid.uuid4())')"
curl -fsS -X POST "$API_BASE/v1/jobs/generations" \
  -H "Authorization: Bearer $LLM_TEXT_OWNER_TOKEN" \
  -H "Idempotency-Key: example-generation-001" \
  -H 'Content-Type: application/json' \
  --data "{\"request_id\":\"$REQUEST_ID\",\"model\":\"finance_assistant\",\"purpose\":\"general_chat\",\"messages\":[{\"role\":\"user\",\"content\":\"Explain this mock API\"}]}"
```

A new submission returns HTTP 202 and `Location: /v1/jobs/<job_id>`; a matching replay returns 200 and **the same job ID**. A mismatch for the same request_id/idempotency key returns HTTP 409. `GET /v1/jobs/by-request/{request_id}` recovers the persisted job after an uncertain POST acknowledgment. A matching request is **never re-dispatched** because the caller retried the POST.

The mock may complete before the POST returns: job `status=completed`, `mock=true`, `result.type=mock`, `result.synthetic=true`. The response is **not** a genuine answer or validated finance plan. Every unmeasured timing/token/GPU metric is `null`.

## Planning payload (trusted Rails server only)

```json
{
  "request_id": "9d89c03e-b08b-4bb2-88f1-e0d65e5c29e7",
  "model": "finance_assistant",
  "purpose": "query_planning",
  "messages": [
    {"role": "system", "content": "Return a validated query plan only."},
    {"role": "user", "content": "Show confirmed food expenses above VND 200,000 in October 2026."}
  ],
  "response_format": {"type": "json_schema", "schema_id": "finance_query_plan_v1"},
  "model_config": {"temperature": 0, "max_output_tokens": 800},
  "context": {"locale": "en", "today": "2026-11-15", "timezone": "Asia/Ho_Chi_Minh"}
}
```

`model_config` allows only `temperature` (0..2), `top_p` (0..1, exclusive at 0), `max_output_tokens` (1..2048), and up to 4 `stop` strings. No per-model native reasoning or JSON-constrained decoding has been verified. Unsupported fields fail with HTTP 422. Input: at most 16 messages, 20,000 characters combined, 131,072 bytes by default, and 12,000 characters per message. Date context is mandatory for `query_planning` and `report_narration`.

## Benchmark request

`POST /v1/jobs/benchmarks` requires a 2–3 element `models` array of **distinct resolved model IDs**, `opt_in=true`, and `max_gpu_seconds` (1..1800). The same `messages`, `purpose`, `response_format`, `model_config`, and `context` fields apply. Optional `model_configs` supplies per-selected-model overrides; only explicitly specified options override the shared configuration. Each run response contains `effective_model_config`, `attempt` and status metadata. This implementation only performs deterministic CPU mock runs and spends **zero GPU seconds**. No actual GPU budgeting, reservations or GPU jobs are available yet. Never use mock results as ranking evidence.

## Status, recovery and failures

The CPU contract distinguishes `queued`, `dispatching`, `running`, `dispatch_uncertain`, `execution_uncertain`, `failed`, `completed` and parent `partial_failed`. Mock jobs normally finish as `completed`. An ambiguous dispatch must never be retried automatically. `POST /v1/jobs/{job_id}/runs/{run_id}/retry` accepts only the latest confirmed `failed` run under a per-client attempt bound; unknown or completed outcomes cannot be retried. HTTP errors: 401 missing/invalid token, 404 missing or unauthorized object, 409 idempotency conflict, 413 body exceeds limit, 422 schema/options, 429 lockout/admission with `Retry-After`. Token brute-force lockout is per ASGI peer, process-local: 3 failures/5 minutes trigger 15 minutes of lockout. See [Security](SECURITY.md) and [Async reliability](ASYNC_RELIABILITY.md).

Never render the model's result as trusted HTML or execute generated SQL, Ruby or tool commands. Use [Finance plans](FINANCE_QUERY_PLANS.md) and validate again inside Rails.

## Gateway protection and observability

The gateway enforces per-ASGI-peer and per-process request ceilings **before** token validation or request-body reading for public/read-only routes and all `/v1/*` routes (defaults: 120/2,000 requests per minute). Auth lockout remains separate: three bad credentials in five minutes block the peer for 900 seconds. Rate responses use HTTP 429 and `Retry-After`; rejected sensitive responses include `Cache-Control: no-store` and security headers. The gateway does not use caller-controlled forwarding headers as peer identity.

Owner-only `GET /v1/ops/metrics` exposes database job status counts plus bounded gateway-process HTTP statistics. Keys include `http_metrics_scope=gateway_process_only`, `http_requests_total`, `http_status_counts`, `route_counts`, `pre_route_rejection_reasons`, `http_latency_ms_mean`, `http_latency_ms_max`, `uptime_seconds`, and `audit_events_dropped`. Fixed route groups prevent arbitrary URLs/client identifiers from becoming metric labels. These are **not** cross-replica/global metrics and are reset when the gateway process restarts. See [Security](SECURITY.md) and [Operations](OPERATIONS.md).

Optional INFO-level, privacy-minimized access audit is enabled via `LLM_TEXT_ACCESS_AUDIT_ENABLED=1`; its event rate is bounded. The offline [token rotation helper](TOKEN_ROTATION.md) stages/finalizes per-client digests or replaces an owner token in a local private environment file; it does not change cloud Secrets or restart a deployment.
