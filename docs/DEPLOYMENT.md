# Deployment — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](DEPLOYMENT.vi.md)


## CPU offline quickstart (safe)

Requires Python 3.11+; no GPU or Modal account required.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
export LLM_TEXT_MODE=mock
export LLM_TEXT_DATABASE_URL='sqlite:///./llm_text_local.sqlite3'
export LLM_TEXT_OWNER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
llm-text-gateway
# Separate terminal: curl http://127.0.0.1:8000/health
```

Do not commit the token, paste it in public logs, or expose the local service outside localhost. Local SQLite uses one gateway process. For PostgreSQL 15+ install `.[postgres]`, back up the database and run **versioned Alembic migrations** using a dedicated private writer URL:

```bash
export LLM_TEXT_MIGRATION_DATABASE_URL='postgresql+psycopg://USER:PRIVATE_PASSWORD@HOST:5432/DATABASE'
PYTHONPATH=src python -m alembic -c db/alembic.ini upgrade head
PYTHONPATH=src python -m alembic -c db/alembic.ini current --check-heads
```

The CPU gateway refuses a PostgreSQL schema with missing tables, missing Alembic version, or unexpected revision; never stamp an unverified old schema. Keep migration-writer credentials out of the gateway deployment Secret.

### Production database boundary

The **hosted ASGI factory** `multi_model_llm_text_ai_inference.api:production_app` requires an **explicit** `LLM_TEXT_DATABASE_URL` with the `postgresql+psycopg` driver and a named database. Missing, empty, malformed, SQLite, alternative dialect and other PostgreSQL-driver URLs fail **before a connection is opened**; credentials are not echoed in configuration errors. PostgreSQL must already have an accepted Alembic schema revision, or startup fails.

The localhost-only `llm-text-gateway` command intentionally uses `api:create_api` instead and **continues to support SQLite for offline demos and tests**. Do not expose that local development entrypoint on a public interface. Both Modal CPU gateway and CPU mock worker apply the production PostgreSQL URL validation; this guard alone does not validate a provider deployment or its network/TLS configuration; deployment validation is documented separately.

### PostgreSQL schema upgrade and quota-window maintenance

Before restarting the CPU gateway, **back up PostgreSQL** and upgrade the existing Alembic revision `20261116_0001` to `20261117_0002` with the authorized migration-writer connection:

```bash
PYTHONPATH=src python -m alembic -c db/alembic.ini upgrade head
PYTHONPATH=src python -m alembic -c db/alembic.ini current --check-heads
```

Revision `20261117_0002` adds `ix_runs_model_status` for pending-model-capacity counts and `ix_usage_windows_bucket_start` for bounded quota-window retention. **The migration does not delete any rows.** Startup schema verification now requires these indexes and the existing named uniqueness constraints; an older or partially migrated database must fail closed until upgraded. Index creation may take locks on large PostgreSQL tables: schedule the migration during an approved maintenance period.

Quota-window cleanup is a **manual, operator-only** procedure on an explicitly configured PostgreSQL connection, never a background job or application startup task:

```bash
export LLM_TEXT_DATABASE_URL='postgresql+psycopg://USER:PRIVATE_PASSWORD@HOST:5432/DATABASE'
PYTHONPATH=src python scripts/operations/jobs.py purge-windows \
  --window-retention-days 7 --batch-limit 1000
# Inspect eligible_expired_quota_windows; only then explicitly approve:
PYTHONPATH=src python scripts/operations/jobs.py purge-windows \
  --window-retention-days 7 --batch-limit 1000 --apply
```

Dry-run is the default. `--apply` deletes at most one bounded batch of quota windows whose **bucket start** is older than the retention cutoff; no active/current daily buckets are eligible. Retention must be between 2 and 3650 days; batch size 1–10000. Run additional batches only after reviewing the count and available PostgreSQL capacity. Old usage counters are deleted, not job history, model state or security audit records. No GPU/Modal execution is involved.

## Modal CPU deployment and opt-in worker

`modal_app.py` declares the CPU gateway and opt-in synthetic CPU worker; it does not mount model weights. That remote CPU workflow was accepted separately and the default mode remains `mock`. Independent private GPU workers exist for Qwen, Ornith Q6_K, Nanbeige Q6_K, Muse Q8_0, Ornith Q8_0 and Nanbeige Q8_0; all six configurations passed an L40S E2E request by November 22, 2026. Their files are `modal_gpu_qwen_p2.py`, `modal_gpu_ornith_p2.py`, `modal_gpu_nanbeige_p2.py`, `modal_gpu_muse_p2.py`, `modal_gpu_ornith_q8_p2.py` and `modal_gpu_nanbeige_q8_p2.py`. No production rollout or public GPU HTTP ingress is implied. Before deployment verify the Modal workspace, environment, Secret names, existing PostgreSQL identity, permissions, budgets and active autoscaler overrides. `LLM_TEXT_MODE=mock` never starts GPU; `modal-cpu-mock` requires opt-in.

## GPU boundary

The private GPU modes are `modal-gpu-qwen`, `modal-gpu-ornith`, `modal-gpu-nanbeige`, `modal-gpu-muse`, `modal-gpu-ornith-q8` and `modal-gpu-nanbeige-q8`. Ornith/Nanbeige Q8_0 are optional alternatives; Q6_K remains the default. Set `LLM_TEXT_GPU_WORKER_ENVIRONMENT` on the gateway to the name of the Modal environment that already contains the selected worker. Ornith and Nanbeige use their existing opt-in switches. Qwen uses the explicit model mode. There are no application-enforced job/day, model-run/day, global GPU admission/day, or pending-run ceilings. Provider hardware and actual costs remain finite. See [inference usage policy](USAGE_POLICY.md); redeploy workers and gateways to apply these source changes.

Qwen uses app `multi-model-llm-text-qwen-strata-p2` and the private Secret `multi-model-llm-text-qwen-postgresql`. Before deploying the app, check the Secret in the Modal environment named by the gateway's `LLM_TEXT_GPU_WORKER_ENVIRONMENT`. Confirm that the Secret contains `LLM_TEXT_DATABASE_URL` and that it points to the **same existing PostgreSQL database** used by the gateway and other GPU workers. No per-model `EXPECTED_DATABASE` variable or new database is required. The worker rejects protected database names and verifies the existing Alembic schema before inference. Gateway health and model lookup check configuration. A completed non-mock request verifies GPU inference for that request.

The L40S worker uses 96 GiB of host RAM and four pinned GGUF shards. The recorded E2E run covers one request in a private deployment. Quality, throughput under load and production operation require separate evidence. The worker is invoked through Modal. Operators must reconcile uncertain attempts before submitting a new request. Select a model-specific mode.

## Single CPU gateway deployment boundary

**Current source configuration:** local `llm-text-gateway` binds to `127.0.0.1` with `workers=1` and `reload=False`. The Modal CPU HTTP gateway `llm_text_cpu_gateway` is declared with `max_containers=1`; the separate CPU mock job worker is **not** another HTTP gateway and can have a different container limit. Anonymous/public pre-auth protection, invalid-token peer lockout, and audit counters are **per gateway process**. In-flight tracking no longer rejects requests; PostgreSQL coordinates idempotency, claims and ownership, not job quotas.

**Read-only acceptance check, only after an explicitly authorized deployment:**

```bash
# Use the correct Modal account/profile and environment; this does not deploy.
modal function autoscaler settings \
  Multi-Model-LLM-Text-AI-Inference/llm_text_cpu_gateway \
  --env YOUR_MODAL_ENVIRONMENT --json
```

Confirm the **effective** `max_containers` is exactly `1` and review any active overrides. The source decorator is **not** an enforceable runtime singleton: Modal allows operator-side autoscaler updates, and replacement deployments or independently exposed application versions may overlap. Ensure only one active HTTP gateway process serves the intended ingress; verify the actual routing and avoid multiple workers or separate gateway services. If the function is not deployed, record the check as **not verified**, not as a pass. Do not infer the total number of gateway processes from job-worker container counts.

**Before allowing two or more HTTP gateway processes**, implement and test shared pre-auth rate limits, peer lockout, and global in-flight admission (for example a trusted edge plus atomic Redis/Valkey state). Fail closed when shared enforcement is unavailable, validate trusted client IP identity through the ingress, and run concurrent multi-process / cross-version tests. The current code **does not provide distributed limits**, even though PostgreSQL job admission itself is transactionally shared. This source-level policy does not replace an effective autoscaler or overlapping-revision audit; a single remote CPU worker call is not a distributed-admission stress test.

## Gateway security configuration

Anonymous/public pre-auth process-local protection (not a quota on authenticated inference) can be configured through `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (default `120`) and `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (default `2000`). Optional sanitized access audit uses `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` plus `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (default `120`); configure INFO log collection separately. See [.env.example](../.env.example), [Security](SECURITY.md), and [Token rotation](TOKEN_ROTATION.md). These local limits are not sufficient for multiple public gateway replicas without shared edge/Redis controls.

### Additional CPU gateway safety settings

All settings below are CPU-local and may be tuned for the operator's measured PostgreSQL and ingress topology. No defaults imply a production SLA:

| Variable | Default | Behavior |
|---|---:|---|
| `LLM_TEXT_TRUSTED_PROXY_CIDRS` | empty | Comma-separated, explicitly trusted **socket** proxy CIDRs; do not enable on Modal before verifying ASGI client-scope behavior |
| `LLM_TEXT_MAX_INFLIGHT_REQUESTS` | legacy | Accepted for compatibility; in-flight count is metrics-only, not an admission ceiling |
| `LLM_TEXT_MAX_INFLIGHT_REQUESTS_PER_PEER` | legacy | Accepted for compatibility; no per-peer in-flight admission ceiling |
| `LLM_TEXT_REQUEST_BODY_TIMEOUT_SECONDS` | 30 | Body-stream read deadline; HTTP 408 on expiry |
| `LLM_TEXT_POSTGRES_POOL_SIZE` | 5 | SQLAlchemy PostgreSQL pool connections per process |
| `LLM_TEXT_POSTGRES_MAX_OVERFLOW` | 5 | Additional PostgreSQL connections per process |
| `LLM_TEXT_POSTGRES_POOL_TIMEOUT_SECONDS` | 5 | Wait for a pool connection |
| `LLM_TEXT_POSTGRES_STATEMENT_TIMEOUT_MS` | 30000 | PostgreSQL server-side statement timeout |
| `LLM_TEXT_POSTGRES_LOCK_TIMEOUT_MS` | 5000 | PostgreSQL server-side lock wait timeout |

The local Uvicorn entry point preserves raw socket peers with `proxy_headers=False`. A separate reverse proxy **must** append or replace `X-Forwarded-For` before trusted CIDRs can safely be enabled. SQLAlchemy pool/operational errors respond HTTP 503 with `Retry-After: 2`, without raw SQL or tokens. On an uncertain POST outcome, recover the original request by `request_id` before any new submission. This implementation has **no shared Redis limits, complete request-execution timeout, or GPU concurrency controls**. See [Security](SECURITY.md) for caveats.

The rotation helper only changes an operator-managed private `.env` file; it does **not** synchronize provider Secrets or automatically make those variables available to the gateway. Use the correct secret management/deployment mechanism to apply them.

## Modal CPU-only Secret provisioning (opt-in)

The App in `modal_app.py` mounts **two distinct existing Secrets**, named `multi-model-llm-text-auth` and `multi-model-llm-text-postgresql`. The authentication Secret contains `LLM_TEXT_OWNER_TOKEN`, optional `LLM_TEXT_CLIENT_KEY_HASHES_JSON` and `LLM_TEXT_MODE=mock`. The database Secret contains only `LLM_TEXT_DATABASE_URL`, a PostgreSQL psycopg connection string. There is **no** GPU, Hugging Face or database migration credential in the CPU gateway function. The deployed CPU gateway and remote worker were validated separately from repository CI; CI does not deploy Modal.

Create a private, owner-only `0600` file with these keys. Do not include `LLM_TEXT_MIGRATION_DATABASE_URL` in that file; migrate from a separate private environment first. Review the exact Modal profile and environment yourself before `--apply`:

```bash
PYTHONPATH=src python scripts/deployment/create_modal_secrets.py --env-file /secure/llm-text-gateway.env
# Explicit opt-in, creates missing Secrets; never overwrites existing Secrets:
PYTHONPATH=src python scripts/deployment/create_modal_secrets.py \
  --env-file /secure/llm-text-gateway.env \
  --profile YOUR_MODAL_PROFILE --environment YOUR_MODAL_ENVIRONMENT --apply
# Only after confirming the target environment and the PostgreSQL schema:
PYTHONPATH=src modal deploy modal_app.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
```

The helper's default is offline dry-run; its `--apply` path contacts Modal and may incur provider charges. It does **not** deploy the App, rotate existing Secrets, or start GPU. Actual deployment commands above are documentation for a responsible operator, not an instruction to automatically execute them.

After authorization and deployment, verify only GETs, supplying a private `0600` file containing the current owner token:

```bash
PYTHONPATH=src python scripts/deployment/verify_cpu_gateway.py \
  --base-url 'https://YOUR_GATEWAY_HOST' \
  --owner-token-file /secure/current-owner-token.txt
```

No redirect is followed, and remote plain HTTP URLs are rejected. Do not use this procedure as a model-readiness or GPU benchmark.


### Optional remote CPU mock dispatcher

The Modal App also defines a **CPU-only** worker function named `llm_text_cpu_mock_job_worker`. It mounts the database Secret, **not** the Bearer-token Secret, and accepts only a run ID plus claim token. It does not load or download models. A separately controlled update to the authentication Secret may set `LLM_TEXT_MODE=modal-cpu-mock` after CPU gateway deployment has been accepted. **Do not enable that mode during initial provisioning**: the provided Secret creation helper sets `mock`. Provider execution of the CPU worker can incur charges. The gateway's lost-acknowledgment behavior is fail-closed: `dispatch_uncertain` retains admission capacity, does not spawn again and must be reconciled by the operator.

### Recovering a never-claimed queued CPU mock run

A dispatcher exception can leave an accepted job `queued`. Do not POST a new request to work around this; recover using the original request ID and inspect its job/run IDs. The following operator command only connects to an **authorized PostgreSQL database**, and only the explicit `--apply` executes one synthetic CPU mock run. It does **not** invoke Modal or GPU:

```bash
export LLM_TEXT_DATABASE_URL='postgresql+psycopg://USER:PRIVATE_PASSWORD@HOST:5432/DATABASE'
PYTHONPATH=src python scripts/operations/jobs.py recover-queued \
  --job-id JOB_UUID --run-id RUN_UUID
# Verify eligible=true and applied=false, and independently confirm no provider call.
PYTHONPATH=src python scripts/operations/jobs.py recover-queued \
  --job-id JOB_UUID --run-id RUN_UUID --apply
```

Default minimum age: 300 seconds since the parent job's last update (minimum override: 60 seconds via `--queued-age-seconds`). The conditional database claim requires status `queued` and **all dispatch/side-effect markers absent**; two simultaneous operators cannot claim the same run. The command prints only a bounded boolean result; `applied=true` means the claim occurred, not that any external service accepted work. This procedure is **CPU mock only** and is deliberately unavailable for uncertain or real provider runs. Always perform a dry run and confirm the exact target before apply.
