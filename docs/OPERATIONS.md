# Operations — CPU gateway

[Tiếng Việt](OPERATIONS.vi.md) · [Security](SECURITY.md) · [Token rotation](TOKEN_ROTATION.md)

Use public `GET /health` for gateway liveness and `GET /v1/models` for **configuration-only** model metadata. Neither route validates GPU readiness. The enhanced bilingual landing is served at `GET /` and `GET /?lang=vi`, without external scripts or GPU activity.

For protected operational counters, use `GET /v1/ops/metrics` with the private **owner** token. A valid named-client token receives HTTP 404. The response includes aggregate database job states and bounded, process-local HTTP counts, route categories, rejection reasons and latency summaries. These are not live global GPU jobs, and all gateway HTTP counters reset on process restart. Preserve metrics privately if longitudinal monitoring is needed.

Configure local protections using `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (default `120`) and `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (default `2000`). The pre-auth budget applies to both read-only public routes and `/v1/*` requests. Too much traffic gives HTTP 429 with `Retry-After: 60`. Token failures have a separate three-strike/five-minute limit and 900-second lockout. A client must wait for `Retry-After` instead of repeatedly retrying.

Set `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` to emit privacy-minimized access metadata to the application logger at INFO level. Set `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (default `120`) to cap event emission; inspect `audit_events_dropped` if traffic exceeds it. Logs never include bearer secrets, client IDs, raw paths, prompts, request IDs or financial details. Production operators must configure INFO log collection explicitly, restrict access and apply retention policies. Use provider/edge logging for cross-replica and infrastructure metrics.

## Recover a request safely

If a POST acknowledgement is lost, use `GET /v1/jobs/by-request/{request_id}` with the **same client's** token. Inspect `completed`, `dispatch_uncertain` and `execution_uncertain` before changing anything. An identical POST with the same idempotency key does not re-dispatch the job. Never retry uncertain future GPU work blindly. Do not delete queued/uncertain jobs just to clear capacity without incident review.

## Rotate tokens without GPU

Use the dry-run-first [offline rotation helper](TOKEN_ROTATION.md) for private `.env` changes. It cannot update a Modal Secret or restart an app. Owner replacement can interrupt requests; named-client rotation supports stage/finalize while retaining the same client ID. Apply the new configuration to the correct environment and verify authenticated read-only GET before retiring credentials.

## Operational boundary

No GPU schedule, GPU worker pool, distributed Redis limiter, automatic worker retry or cost telemetry is installed. Unmeasured GPU/CPU-token metrics remain `null`. Use SQLite only for local one-process mock operation; PostgreSQL cross-process CI tests and operator validation are required before scaling gateway replicas. Keep provider-level spending safeguards in place for any future GPU deployment.

## PostgreSQL-wide durable admission and maintenance

The gateway has PostgreSQL transaction-based per-client windows for accepted jobs/day, accepted model-runs/day and job GET polling/minute. Separate model lock rows serialize pending runs per model across clients. Jobs/minute retains a rolling-minute count; all these admissions require the client row lock. Failed transactions do not charge quota. The baseline settings are `100` jobs/day, `200` model runs/day, `120` polls/minute and `20` outstanding runs/model. The owner and each named client have independent day/poll windows. These are **logical work ceilings**, not provider billing hard stops.

The run protocol uses an atomic queued→dispatching claim, `claim_token`-fenced start/finish, separate `dispatch_uncertain` and `execution_uncertain` states, and an explicit POST retry for the latest confirmed-failed run only (up to two attempts by default). Stale work retains capacity: never interpret a timeout as permission to dispatch again. A late matching worker can still complete a reconciled uncertain attempt. There is no external GPU dispatcher in this CPU-only release.

Read-only by default, requiring a **private** PostgreSQL URL and the expected Alembic revision:

```bash
PYTHONPATH=src python scripts/operations/jobs.py snapshot
PYTHONPATH=src python scripts/operations/jobs.py reconcile
PYTHONPATH=src python scripts/operations/jobs.py purge --retention-days 90
# Carefully reviewed, explicit mutations only:
PYTHONPATH=src python scripts/operations/jobs.py reconcile --apply
PYTHONPATH=src python scripts/operations/jobs.py purge --retention-days 90 --apply
```

`reconcile --apply` only classifies overdue dispatch/running as uncertain; it **never** retries or calls workers. `purge --apply` only removes old, terminal jobs where **every** attempt is terminal. Review a private database backup before deleting records. Never purge uncertain work to bypass capacity limits. No schedule is enabled by default. Production monitoring and Modal budget enforcement are separate operator responsibilities.

The owner-only `/v1/ops/metrics` includes database run status totals and stale counts; local HTTP stats still reset with each process. CPU mock does not reserve or report a fabricated GPU dollar amount. Estimated GPU budget and real GPU metrics remain future work until a separately accepted GPU execution path is present.
