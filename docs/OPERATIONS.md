# Operations — CPU gateway

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](OPERATIONS.vi.md)


Use public `GET /health` for gateway liveness and `GET /v1/models` for **configuration-only** model metadata. Neither route validates GPU readiness. The enhanced bilingual landing is served at `GET /` and `GET /?lang=vi`, without external scripts or GPU activity.

For protected operational counters, use `GET /v1/ops/metrics` with the private **owner** token. A valid named-client token receives HTTP 404. The response includes aggregate database job states and bounded, process-local HTTP counts, route categories, rejection reasons and latency summaries. These are not live global GPU jobs, and all gateway HTTP counters reset on process restart. Preserve metrics privately if longitudinal monitoring is needed.

Configure public-route protections using `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (default `120`) and `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (default `2000`). The pre-auth request budget applies only to **public/anonymous routes**, including `GET /health` and public `GET /v1/models`. Protected `/v1/*` endpoints authenticate first: a valid Bearer token does **not** consume the public budget. Excess public traffic returns HTTP 429 with `Retry-After: 60`. Bad-token attempts follow a separate per-peer three-strike/five-minute, 900-second lockout, which even a valid token cannot bypass until it expires. Respect `Retry-After`. Neither mechanism is an authenticated inference/polling quota.

Set `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` to emit privacy-minimized access metadata to the application logger at INFO level. Set `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (default `120`) to cap event emission; inspect `audit_events_dropped` if traffic exceeds it. Logs never include bearer secrets, client IDs, raw paths, prompts, request IDs or financial details. Production operators must configure INFO log collection explicitly, restrict access and apply retention policies. Use provider/edge logging for cross-replica and infrastructure metrics.

## Recover a request safely

If a POST acknowledgement is lost, use `GET /v1/jobs/by-request/{request_id}` with the **same client's** token. Inspect `completed`, `dispatch_uncertain` and `execution_uncertain` before changing anything. An identical POST with the same idempotency key does not re-dispatch the job. Never retry a GPU request with an uncertain outcome blindly. Do not delete queued/uncertain jobs just to clear capacity without incident review.

## Rotate tokens without GPU

Use the dry-run-first [offline rotation helper](TOKEN_ROTATION.md) for private `.env` changes. It cannot update a Modal Secret or restart an app. Owner replacement can interrupt requests; named-client rotation supports stage/finalize while retaining the same client ID. Apply the new configuration to the correct environment and verify authenticated read-only GET before retiring credentials.

## Operational boundary

No always-on GPU schedule, shared GPU worker pool, automatic worker retry or verified USD cost telemetry is installed. Published L40S measurements describe the tested runtime configurations. Monitor availability, evaluate answer quality and measure throughput and billing separately in your deployment. Unmeasured metrics remain `null`. SQLite is only for local one-process CPU mock; Verify the deployed Redis backend, shared namespace, ingress identity, PostgreSQL pool capacity and effective container limits before scaling gateway replicas. Monitor spending at the provider.

## PostgreSQL-wide durable admission and maintenance

PostgreSQL transaction and row locks coordinate client identity, idempotency, model claims and recovery; they do **not** impose a job/day, model-run/day, authenticated polling, pending-run or in-flight admission quota. Legacy quota-window tables, indexes and environment settings remain solely for backward compatibility and optional maintenance; their historical counters do **not** reject currently authenticated inference. **No application-imposed authenticated inference quota** applies. Pre-auth abuse throttling, invalid-token lockout, provider billing and physical/transport capacity remain separate constraints.

The run protocol uses atomic queued-to-dispatching claims, `claim_token`-fenced start/finish, and distinct `dispatch_uncertain` and `execution_uncertain` states. An uncertain worker remains subject to reconciliation; a timeout is never permission to execute the same GPU work again. Explicit POST retry is only for the latest confirmed-failed CPU-mode run under its existing attempt policy; private GPU mode retry is rejected with HTTP 409. Opt-in private GPU dispatchers exist; they are not public GPU ingress or a production SLA.

Read-only by default, requiring a **private** PostgreSQL URL and the expected Alembic revision:

```bash
PYTHONPATH=src python scripts/operations/jobs.py snapshot
PYTHONPATH=src python scripts/operations/jobs.py reconcile
PYTHONPATH=src python scripts/operations/jobs.py purge --retention-days 90
PYTHONPATH=src python scripts/operations/jobs.py purge-windows --window-retention-days 7
# Carefully reviewed, explicit mutations only:
PYTHONPATH=src python scripts/operations/jobs.py reconcile --apply
PYTHONPATH=src python scripts/operations/jobs.py purge --retention-days 90 --apply
PYTHONPATH=src python scripts/operations/jobs.py purge-windows --window-retention-days 7 --batch-limit 1000 --apply
```

`reconcile --apply` only classifies overdue dispatch/running as uncertain; it **never** retries or calls workers. `purge --apply` only removes old, terminal jobs where **every** attempt is terminal. `purge-windows --apply` deletes only quota buckets older than the selected 2–3650-day retention in bounded batches (default seven days, 1000 rows). Neither action automatically runs; inspect dry-run counts and back up PostgreSQL before deletion. Never purge uncertain work to hide or bypass reconciliation of an unresolved execution. The expected Alembic schema revision is `20261212_0004`; the earlier migration `20261117_0002` adds indexes without deleting data. No schedule is enabled by default. Production monitoring and Modal budget enforcement are separate operator responsibilities.

The owner-only `/v1/ops/metrics` includes database run status totals and stale counts; local HTTP stats still reset with each process. CPU mock does not reserve or report a fabricated GPU dollar amount. Use provider billing for actual USD costs and measure concurrent throughput and availability under your own workload.

## Queue and cost monitoring

Sample `oldest_job_with_queued_run_seconds` and `uncertain_run_count` from owner-only `GET /v1/ops/metrics` or `jobs.py snapshot`. The first measures the age of the oldest job with a queued attempt, including retried jobs. It is `null` when the queue is empty. The second counts runs currently in either uncertain state. These are point-in-time gauges. Alert when the oldest queued job exceeds your operating target or uncertain runs accumulate. Check worker and provider state and preview `jobs.py reconcile` before applying it.

Choose a retention window that covers the time clients need to recover jobs or reconcile idempotent submissions. Preview `jobs.py purge --retention-days 90`, check backups and apply within an operator-managed maintenance window. For GPU deployments, configure provider spend alerts or spending controls where available. Check active worker count and actual billed spend before increasing traffic. Use shared ingress traffic controls when scaling to multiple gateway processes.
