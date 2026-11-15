# Async reliability — English

[Tiếng Việt](ASYNC_RELIABILITY.vi.md)

CPU phase: PostgreSQL/SQLite metadata (owner, request ID, idempotency key, digests, resolved immutable model IDs, synthetic result), unique constraints on `(client_id, request_id)` and `(client_id, idempotency_key)`, transactional per-client quota-row locks for PostgreSQL. Replays return the same job; conflicting submissions return 409. GET by-request recovers a missing POST response. A mock run now uses claim-token-fenced conditional start/finish transitions; this is not yet a remote GPU worker lease protocol. Raw prompts are not stored. For local SQLite use a single process.

The CPU phase includes attempt records, claim fencing, uncertain-state classification, explicit confirmed-failure retries, stale inspection and terminal retention. A future GPU phase still requires real remote worker leases/heartbeats, GPU budget reservation, provider-call reconciliation and safe cancellation. Do not deploy this source in a mode other than `mock`.

## Durable CPU run lifecycle

PostgreSQL admission holds a client lock, then model locks in sorted order. Each run attempt has a unique `(job_id, model_id, attempt_count)`, one claim token, distinct dispatch and execution timestamps, and an optional provider call ID. A worker must win a conditional database update for both start and finish; a stale or guessed claim token cannot complete a run. A run with uncertain dispatch or execution is not treated as confirmed failure. The authenticated, job-owner-scoped POST retry route is `/v1/jobs/{job_id}/runs/{run_id}/retry`, and only the latest **confirmed failed** run may be retried, bounded by `LLM_TEXT_MAX_RETRY_ATTEMPTS`. The default local CPU mock completes synchronously; an opt-in remote **Modal CPU mock** worker is defined, but not live-accepted. There are no GPU workers or heartbeat leases. The operator reconcile script only marks overdue work uncertain. Retention purge excludes all uncertain jobs.

PostgreSQL cross-process concurrency regression tests are included in GitHub Actions with a PostgreSQL 15 service, but the local SQLite test suite alone does not validate production infrastructure. No inference is started by the tests.
