# API security and privacy

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](SECURITY.vi.md)


## Request protection

- Protected `/v1/*` routes require an owner Bearer token or a per-client token verified using SHA-256 digest mappings. **Only** `GET /v1/models` is public in `/v1/*`; static `GET /`, `/docs/api` and `GET /health` are public. The public routes cannot load a model or schedule GPU work.
- **Public/anonymous** routes retain per-ASGI-peer and deployment-wide request protection (process-wide offline) (defaults: `120` and `2000` requests per minute). Protected routes authenticate first: a valid token bypasses the public rate budget. Invalid tokens remain subject to peer lockout. These public limits do not cap authenticated inference usage.
- Independently, **three invalid tokens within five minutes** lock the ASGI peer for **900 seconds**, even if a subsequently supplied token is valid. A finite, bounded table tracks peers; live lockout records cannot be evicted by new peer identities. Never infer identity from untrusted `X-Forwarded-For` headers. Configure trusted proxy identity rewriting at the ingress.
- Token values must be printable ASCII of length 24–1024. Per-client SHA-256 hashes belong in `LLM_TEXT_CLIENT_KEY_HASHES_JSON` as `{"rails_client":["64-character-lowercase-sha256"]}`. Duplicate digests across clients or between a client and owner fail startup.
- Authentication happens before reading protected POST bodies. No arbitrary HTTP body-size cap is enforced for authenticated text inference. Schema errors omit submitted input; unsupported model options fail with HTTP 422. Client-supplied `client_id` is not accepted.
- Owner and client jobs are strictly scoped by the validated owner/client ID, including `request_id` recovery. Possessing an owner token does **not** automatically reveal other clients' jobs; operational counters are owner-only.

## Access audit and operational metrics

`GET /v1/ops/metrics` requires the owner token. Its response adds process-local bounded aggregates to database job counts: `http_requests_total`, `http_status_counts`, `route_counts`, `pre_route_rejection_reasons`, average/maximum observed HTTP latency, process uptime and `audit_events_dropped`. These values are **not** global GPU-job counts or cross-replica telemetry. HTTP observations reset with the gateway process. The current request is recorded after the metrics response is constructed.

Optional access audit uses fixed route categories (not raw URL paths), HTTP methods, status codes, bounded duration and fixed rejection reasons. It never serializes arbitrary client identities, user text, tokens, request IDs, financial records, hashes or raw exception strings. Enable it explicitly with `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` and configure application INFO logging to actually retain events. Event emission is bounded by `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE`; excess events are counted instead of logged. Do not treat this as tamper-proof/compliance-grade audit storage. Keep operator logs private and apply your retention policy.

The gateway emits `Cache-Control: no-store` on `/v1/*`, and applies `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options` and a restrictive content security policy. HTTPS termination, trusted reverse proxies, CSP reviews and log retention are still deployment responsibilities.

## Shared gateway protection

Hosted gateways require `LLM_TEXT_REDIS_URL` with certificate-validated TLS and a common `LLM_TEXT_REDIS_NAMESPACE`. Atomic Lua scripts use Redis server time to enforce a sliding public-request budget and peer lockout across replicas. Only short-lived peer digests and counters are stored; never store prompts or bearer tokens in Redis. Use a dedicated instance or isolated namespace, prevent eviction of active security keys and preserve state across replica replacement. When the backend is unavailable, startup fails or requests return sanitized HTTP 503; there is no local fallback.

Offline mock runs without Redis using process-local protection. HTTP counters, audit and in-flight accounting remain process-local and do not impose authenticated inference quotas. Container limits are set at deployment, not in business logic. Verify the actual provider ingress identity chain, Redis policy, connection budget and autoscaler before increasing the replica count.

## Scope and limits

The hosted rate ceilings and lockouts coordinate through Redis; the offline guard does not. Do not route production traffic through offline mode. PostgreSQL transaction locks protect job identity, claim fencing and idempotency without daily admission quotas. The CI workflow contains real-PostgreSQL cross-process tests for shared idempotency and job admission. These tests do **not** establish Modal multi-replica behavior, production-scale load resilience or exhaustive concurrent failure coverage. SQLite is one-process/local only. The CPU code contains no GPU reservations, GPU worker leases, heartbeat, or workspace billing limits.

CPU mock does not persist raw prompts; its result data is synthetic. User-supplied `model_config.stop` strings are validated and included in request identity hashes but not persisted in `runs.config_json` or returned in job views, since they may contain sensitive text and the mock engine does not consume them. This is data minimization, **not encryption**. Operators must protect database contents, access, transport, backups and logs. Existing database rows are not automatically scrubbed; job retention requires explicit operator cleanup, not an automatic 90-day TTL, and active/uncertain jobs cannot be deleted by terminal cleanup. Sensitive real inference requires separately reviewed transport, retention, encryption and execution fencing. Billing remains operator-controlled; no application-level spending cap is enforced. Never execute generated SQL/Ruby, and always validate suggested financial filters within the authenticated Rails workspace using authoritative confirmed transactions and Tag projection semantics.

**Completed-result persistence:** Both synthetic CPU mock and real GPU completions are written to `runs.result_json`, with measurements in `runs.metrics_json`. For private GPU runs those records are held in the single configured shared PostgreSQL; they can contain sensitive generated text, including parts of submitted prompts echoed by the model. Raw prompt fields are not stored as such. No application-layer encryption or automatic TTL deletion protects these stored results. Protect database access, transport, storage and backups; use synthetic inputs until sensitive-data retention and handling have been separately reviewed.

This project is self-hosted source, **not** an enterprise authentication system, managed multi-tenant SaaS, security certification, or cost guarantee.

## CPU gateway hardening controls

**Trusted proxy identity is opt-in** through `LLM_TEXT_TRUSTED_PROXY_CIDRS` (comma-separated CIDRs; empty by default). Use it only when the actual connected socket peer is verified to be an allowed reverse proxy, that proxy **appends or replaces** `X-Forwarded-For`, and the ASGI server preserves the socket `scope["client"]` without doing its own proxy-header rewriting. The gateway selects the rightmost untrusted IP across a valid forwarding chain; missing, invalid, excessively long or duplicate headers fall back to the socket peer. Requests received directly from untrusted peers never use forwarding headers. Local Uvicorn is explicitly configured with `proxy_headers=False`. The managed ASGI socket/proxy behavior in Modal is **not verified**: do not enable this setting there until a live, authorized ingress review confirms the entire chain. Peer-level lockout may still affect users sharing one NAT/proxy; do not treat IP identity as a per-user identity.

**HTTP in-flight accounting** is metrics-only. Legacy in-flight environment settings are accepted for compatibility but do not reject legitimate requests based on how many are in progress. Owner-only metrics include `http_inflight_current`, `http_inflight_peak`, and `http_inflight_rejected`. These counts are **per CPU gateway process**, not cross-replica or GPU concurrency. An ASGI-level permit is held through completion of the HTTP response body, including streaming, but does not bound detached background work, backend execution after response completion, network socket counts or Modal container billing.

**Body streaming timeout**: `LLM_TEXT_REQUEST_BODY_TIMEOUT_SECONDS` (default 30) bounds the request-body read in the application and produces HTTP 408 on expiry. The ingress must still set its own connection, header, idle and slowloris controls. This is not an end-to-end HTTP execution timeout; persistent jobs and uncertain dispatch must not be cancelled or retried blindly.

**PostgreSQL protections**: the gateway uses bounded SQLAlchemy pooling and server-side timeouts, configurable via `LLM_TEXT_POSTGRES_POOL_SIZE` (5), `LLM_TEXT_POSTGRES_MAX_OVERFLOW` (5), `LLM_TEXT_POSTGRES_POOL_TIMEOUT_SECONDS` (5), `LLM_TEXT_POSTGRES_STATEMENT_TIMEOUT_MS` (30000), and `LLM_TEXT_POSTGRES_LOCK_TIMEOUT_MS` (5000). They are conservative starting values, **not** measured provider-appropriate settings. SQLAlchemy operational/pool-timeout errors return sanitized HTTP 503 with `Retry-After: 2`; clients should recover by their original `request_id` before attempting a new submission. Pool sizing must account for every gateway and worker process sharing the DB. PostgreSQL lock/statement timeouts may abort a transaction; accepted-but-uncertain dispatch still requires reconciliation. Local SQLite behavior remains unchanged. Full live database-failure/overload tests remain necessary before public service.

## PostgreSQL schema integrity and quota-window maintenance

Alembic revision `20261117_0002` adds a `(model_id, status)` run index and a historical quota-window `bucket_start` index. Startup verifies the required table columns, named indexes, uniqueness constraints and the Alembic revision. Schema upgrades require an authorized backup/migration operation; missing indexes or mismatched revisions fail closed. Migration creates indexes only and performs **no automatic deletion**.

The `purge-windows` operator CLI defaults to a read-only preview and requires an explicit `--apply` for a bounded batch. Only quota-window bucket starts older than the operator-selected 2–3650 day cutoff qualify (default seven days; at most 1000 rows by default). Current and previous-day daily windows remain safe; there is no background schedule, API endpoint, worker, GPU call or Modal action. Operators must review the retention policy and migration/cleanup timing before applying against live databases.

## Operator-controlled recovery for never-claimed queued runs (CPU mock)

A dispatcher can fail after a job is durably inserted but **before** a run is claimed. Such a job remains `queued` until reconciliation; it no longer consumes an application-level pending-run quota. The gateway records `CPU_DISPATCH_NOT_CLAIMED` on still-unclaimed runs when it catches a dispatch exception; the marker is diagnostic, **not proof by itself** that recovery is safe.

The operator CLI offers an **explicit, single-run, dry-run-first** recovery path. An eligible run must be `queued` and have no claim token, dispatch timestamp, start/finish timestamp, provider call ID, or result/metrics. The parent job must be at least 300 seconds old by `updated_at` (the minimum configurable age is 60 seconds). When `--apply` is used, the PostgreSQL conditional UPDATE atomically claims that exact run and prevents competing recoveries from executing it twice. This action uses the original accepted run, not a new submission; current admission does not charge daily job/model quotas.

This recovery action executes a **local synthetic CPU mock only**. It never imports Modal, starts remote work, or runs GPU. Replays of an idempotent HTTP submission do not trigger automatic recovery. Claimed, failed, `dispatch_uncertain` and `execution_uncertain` runs are never eligible. Recovery of future real-inference/provider calls requires a separately reviewed durable outbox and execution-fencing design; this CPU-only operator path must **not** be represented as production-grade inference recovery.

See [Deployment](DEPLOYMENT.md) for the exact dry-run and apply commands. Keep the database connection private, authorize each recovery, and never automate `--apply` for arbitrary queued runs.
