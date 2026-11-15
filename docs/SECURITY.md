# API security and privacy

[Tiếng Việt](SECURITY.vi.md) · [Token rotation](TOKEN_ROTATION.md)

## Request protection

- Protected `/v1/*` routes require an owner Bearer token or a per-client token verified using SHA-256 digest mappings. **Only** `GET /v1/models` is public in `/v1/*`; static `GET /`, `/docs/api` and `GET /health` are public. The public routes cannot load a model or schedule GPU work.
- Before comparing credentials or parsing request bodies, the gateway enforces **per-ASGI-peer** and **per-process** request ceilings (defaults: `120` and `2000` requests per minute). Excess requests receive HTTP 429 with `Retry-After`. Both public metadata and protected routes consume these local budgets.
- Independently, **three invalid tokens within five minutes** lock the ASGI peer for **900 seconds**, even if a subsequently supplied token is valid. A finite, bounded table tracks peers; live lockout records cannot be evicted by new peer identities. Never infer identity from untrusted `X-Forwarded-For` headers. Configure trusted proxy identity rewriting at the ingress.
- Token values must be printable ASCII of length 24–1024. Per-client SHA-256 hashes belong in `LLM_TEXT_CLIENT_KEY_HASHES_JSON` as `{"rails_client":["64-character-lowercase-sha256"]}`. Duplicate digests across clients or between a client and owner fail startup.
- Authentication happens before reading protected POST bodies. The default 128 KiB body cap also covers streamed requests without `Content-Length`. Schema errors omit submitted input; unsupported model options fail with HTTP 422. Client-supplied `client_id` is not accepted.
- Owner and client jobs are strictly scoped by the validated owner/client ID, including `request_id` recovery. Possessing an owner token does **not** automatically reveal other clients' jobs; operational counters are owner-only.

## Access audit and operational metrics

`GET /v1/ops/metrics` requires the owner token. Its response adds process-local bounded aggregates to database job counts: `http_requests_total`, `http_status_counts`, `route_counts`, `pre_route_rejection_reasons`, average/maximum observed HTTP latency, process uptime and `audit_events_dropped`. These values are **not** global GPU-job counts or cross-replica telemetry. HTTP observations reset with the gateway process. The current request is recorded after the metrics response is constructed.

Optional access audit uses fixed route categories (not raw URL paths), HTTP methods, status codes, bounded duration and fixed rejection reasons. It never serializes arbitrary client identities, user text, tokens, request IDs, financial records, hashes or raw exception strings. Enable it explicitly with `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` and configure application INFO logging to actually retain events. Event emission is bounded by `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE`; excess events are counted instead of logged. Do not treat this as tamper-proof/compliance-grade audit storage. Keep operator logs private and apply your retention policy.

The gateway emits `Cache-Control: no-store` on `/v1/*`, and applies `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options` and a restrictive content security policy. HTTPS termination, trusted reverse proxies, CSP reviews and log retention are still deployment responsibilities.

## Scope and limits

These CPU-local rate ceilings and lockouts **do not coordinate across gateway replicas**. Multiple instances need a trusted-edge rate limiter or shared Redis/Valkey implementation with atomic limits before exposure to untrusted traffic. Per-client job admission is backed by PostgreSQL transactional quota rows but has **not** undergone a live, multi-instance PostgreSQL concurrency acceptance test. SQLite is one-process/local only. The CPU code contains no GPU reservations, GPU worker leases, heartbeat, or workspace billing limits.

No raw prompt is persisted by the current mock store; result data is synthetic. Future real inference must implement explicit data retention, encryption requirements, worker execution fencing and provider spending safeguards before accepting sensitive financial data. Never execute generated SQL/Ruby, and always validate suggested financial filters within the authenticated Rails workspace using authoritative confirmed transactions and Tag projection semantics.

This project is self-hosted source, **not** an enterprise authentication system, managed multi-tenant SaaS, security certification, or cost guarantee.
