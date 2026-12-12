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
export LLM_TEXT_API_BEARER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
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

Before restarting any gateway or worker, **back up PostgreSQL** and upgrade the existing Alembic schema to `20261212_0004` with the authorized migration-writer connection. The additive migrations preserve existing rows. Revision `20261128_0003` records execution identity; `20261212_0004` adds nullable lifecycle-clock provenance. Old timestamps are not backfilled. Unknown execution routes cannot be recovered or retried. Resolve active jobs before a coordinated schema/gateway/worker upgrade; older workers require their original schema revision.

```bash
PYTHONPATH=src python -m alembic -c db/alembic.ini upgrade head
PYTHONPATH=src python -m alembic -c db/alembic.ini current --check-heads
```

Revision `20261117_0002` adds `ix_runs_model_status` for model/status queries and `ix_usage_windows_bucket_start` for bounded quota-window retention. **The migration does not delete any rows.** Startup schema verification requires these indexes and the existing named uniqueness constraints; an older or partially migrated database must fail closed until upgraded. Index creation may take locks on large PostgreSQL tables: schedule the migration during an approved maintenance period.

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

`modal_app.py` declares the CPU gateway and opt-in synthetic CPU worker, without mounting model weights. For private GPU inference deploy the four canonical worker entrypoints listed below. Validate the workspace, environment, Secrets, shared PostgreSQL identity, permissions, budgets and autoscaler overrides. Mode `mock` never starts GPU; `modal-cpu-mock` requires opt-in.

## GPU boundary

### Recommended shared gateway

Use canonical `LLM_TEXT_MODE=modal` with one HTTPS URL, one token and one shared PostgreSQL database. Each request's JSON `model` selects a private worker. A new installation can use one Modal environment; separate existing environments are optional, not required.

1. Choose one named PostgreSQL database (reuse an existing suitable database), verify identity, back it up and upgrade to `20261212_0004` with the dedicated migration-writer credential as above. Do not mount migration credentials in runtime workers.
2. Install the Modal/PostgreSQL extras. Prepare verified pinned weights in the Volumes and paths declared by the selected entrypoints; see [model catalog and artifacts](MODEL_CATALOG.md). Qwen's accepted profile uses 96 GiB host RAM. Reuse suitable existing Volumes.
3. Configure `multi-model-llm-text-postgresql` with `LLM_TEXT_DATABASE_URL` for runtime access to the same database. Use role-specific credentials if needed. Configure the gateway-only `multi-model-llm-text-auth` with the owner token and optional client digests; preserve existing keys. All workers accept a valid operator-selected DB Secret name via `LLM_TEXT_DATABASE_SECRET_NAME` at deployment time, but the canonical default is the shared Secret.
4. Add the following non-secret settings to the gateway auth Secret:

   ```dotenv
   LLM_TEXT_MODE=modal
   LLM_TEXT_ENABLED_MODELS=qwen3p8_flash_next,ornith_1_5_35b_a3b,nanbeige4_3_33b,muse_glimmer_30b
   LLM_TEXT_GPU_WORKER_ENVIRONMENT=YOUR_MODAL_ENVIRONMENT
   ```

   Enable only the intended primary IDs. Optional `LLM_TEXT_GPU_WORKER_ENVIRONMENTS_JSON` maps enabled canonical model IDs to existing environment names. Omit it for one environment. Multiple Secrets or roles do not imply multiple databases.

   Alternatively pass the same non-secret settings in the deployment shell for the gateway. For a verified direct-session runtime URL, explicitly set `LLM_TEXT_LIVE_FROM_DATABASE_URL=1` in both gateway and Nanbeige deployment shells; otherwise use a separate direct-session `LLM_TEXT_LIVE_POSTGRESQL_DSN` in their database Secrets. Never enable this option for a transaction pooler.

5. Deploy the selected worker entrypoints from the exact intended checkout first: `modal_gpu_qwen.py`, `modal_gpu_ornith.py`, `modal_gpu_nanbeige.py`, `modal_gpu_muse.py`. Then deploy `modal_app.py` as the shared HTTP gateway. Use the explicit profile/environment arguments shown in the example below for every entrypoint, with the authorized environment for that worker. Verify budgets, permissions, pinned weights, runtime Secret names and effective autoscaler before deployment. Use the same Redis namespace for all active gateway revisions.
6. Verify GET `/health` reports mode `modal` and GET `/v1/models` returns the enabled IDs. These are CPU configuration checks, not GPU readiness. Confirm authenticated model details, then use the notebook's shared URL/token and preview first. Opt in to live inference only with an approved budget. Preserve request IDs and use GET-only recovery for uncertain outcomes.

The source default is `mock`.

### Prepare weights and deploy from one checkout

The following instructions are for self-hosting operators, not CI. Use Python 3.11+, one selected Modal environment, migrated PostgreSQL and the Secrets from the preceding steps. Install extras from the checkout root:

```bash
python -m pip install -e '.[postgres,modal]'
```

| Model | Volume (exact name) | Worker path |
|---|---|---|
| Qwen | `multi-model-llm-text-qwen-weights` | `/weights/f5d175de2cf7f720d45d6064019a81fcf056e986/UD-IQ4_XS/` |
| Ornith | `multi-model-llm-text-ornith-weights` | `/weights/ornith-q8/Ornith-1.5-35B-Q8_0.gguf` |
| Nanbeige | `multi-model-llm-text-nanbeige-weights` | `/weights/nanbeige-q8/Nanbeige4.3-33B-q8_0.gguf` |
| Muse | `multi-model-llm-text-muse-weights` | `/weights/muse/Muse-Glimmer-30B-Q8_0.gguf` |

Acquire the exact repository, revision and filename from the model catalog; verify byte length and full-file SHA-256 before uploading to the Volume. Profiles [Ornith](../models/ornith_q8.preflight.json), [Nanbeige](../models/nanbeige_q8.preflight.json), [Muse](../models/muse_glimmer_q8.preflight.json) contain the reference values. Qwen requires all four shards and verified-manifest.json with the exact repo, revision and ordered shards entries (name, bytes, sha256); compare the SHARDS constants in [Strata adapter](../src/multi_model_llm_text_ai_inference/engines/strata_qwen.py). Write the manifest only after verifying the full files; the worker checks manifest and size, not a replacement for hashing. Create or reuse the matching Volumes with the Modal CLI/dashboard and upload files to the relative path with /weights removed.

#### Prepare a fresh environment

All four pinned weight sets total **196.28 GB** (196,282,598,650 bytes, about 182.80 GiB), excluding runtime images, cache, temporary files and the database. Acquire only enabled models. Check storage costs and disk space first. These operator commands are not CI steps; skip them for CPU mock.

| Model | Weight size GB (decimal) |
|---|---:|
| Qwen | 93.67 |
| Ornith | 37.80 |
| Nanbeige | 35.20 |
| Muse | 29.61 |

Install the Hugging Face CLI (huggingface_hub package) and the Modal extras above. Authenticate your own CLI, select a profile/environment and a weight directory **outside the repository**. Example for Ornith; create the Volume once if absent, do not overwrite an existing Volume:

```bash
set -euo pipefail
export MODAL_PROFILE=YOUR_MODAL_PROFILE
export MODAL_ENVIRONMENT=YOUR_MODAL_ENVIRONMENT
export WEIGHT_DIR=/path/to/weights/ornith
modal volume create multi-model-llm-text-ornith-weights --profile "$MODAL_PROFILE" --env "$MODAL_ENVIRONMENT"
hf download ornith-ai/Ornith-1.5-35B-A3B-GGUF Ornith-1.5-35B-Q8_0.gguf --revision 12393612fd4f730ff5aadc23e9b8f9648aa49ceb --local-dir "$WEIGHT_DIR"
test "$(wc -c < "$WEIGHT_DIR/Ornith-1.5-35B-Q8_0.gguf")" = 37802149280
(cd "$WEIGHT_DIR" && printf '%s  %s\n' de46c4baf4b4dd85ea438bb0f757f21c38841a353506579979bba114311658c3 Ornith-1.5-35B-Q8_0.gguf | sha256sum -c -)
modal volume put multi-model-llm-text-ornith-weights "$WEIGHT_DIR/Ornith-1.5-35B-Q8_0.gguf" /ornith-q8/ --profile "$MODAL_PROFILE" --env "$MODAL_ENVIRONMENT"
```

Repeat for Nanbeige/Muse using source_repo, source_revision, filename, expected_bytes and expected_sha256 in the linked JSON profiles and the exact Volume/destination in the table. Stop on any size/hash mismatch. Do not upload with --force. For Qwen, download the four exact shards at the catalog repository/revision, verify each against SHARDS in the Strata adapter, then create verified-manifest.json using the structure above; upload all four files and the manifest to the revision/UD-IQ4_XS directory of the Qwen Volume.

Create the authentication and PostgreSQL Secrets in the Modal dashboard in your selected environment: `multi-model-llm-text-postgresql` contains the runtime PostgreSQL URL (not the migration URL); `multi-model-llm-text-auth` contains the owner token, optional client digests and the three GPU settings in step 4. Use the exact keys and values in steps 3–4; keep real tokens/URLs out of Git and command history. For existing Secrets, review permissions and preserve existing keys before changing them. The create_modal_secrets.py helper in the CPU section supports mock mode only, not GPU provisioning. Create the gateway-only Redis Secret as described in the autoscaling section. No separate database or Secret per model is required.

After verifying weights, Secrets, database and budget, deploy enabled workers first and the gateway last. Example for all four models in one profile and environment:

```bash
PYTHONPATH=src modal deploy modal_gpu_qwen.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
PYTHONPATH=src modal deploy modal_gpu_ornith.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
PYTHONPATH=src modal deploy modal_gpu_nanbeige.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
PYTHONPATH=src modal deploy modal_gpu_muse.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
PYTHONPATH=src modal deploy modal_app.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
```

Deploy only workers corresponding to enabled IDs; separate environments or databases are unnecessary. Check configuration with GET /health, GET /v1/models and authenticated GET /v1/models/{model_id}, then preview the notebook. These GETs do not establish GPU readiness. Verify the effective autoscaler as described below.

### First private GPU comparison

Use the shared gateway configuration above for new GPU requests. Existing stored requests remain available through owner-scoped GET recovery; unrecognized execution routes are read-only and their runtime identity is not certified. Do not replay uncertain jobs. See [GGUF configuration](MODEL_CATALOG.md) and [usage policy](USAGE_POLICY.md).

After deploying the canonical workers and gateway, open the [notebook](../notebooks/gpu_api_comparison.ipynb). Configure both `LLM_TEXT_API_BASE_URL` and `LLM_TEXT_API_BEARER_TOKEN` through environment variables or Colab/Kaggle Secrets; missing credentials are requested through hidden input; keep `SECRET_PROVIDER = "auto"` unless an explicit provider is required. Enable Internet in Kaggle for remote gateway access. For an optional connection check, select `RUN_MODE = "preflight"`. To test one model, select one ID and one case, review the preview, then select `RUN_MODE = "live"` only if you accept GPU charges. Live mode checks connectivity automatically. The default four-case comparison plans 16 jobs. Verify non-mock text and runtime identity; keep the original request ID for GET-only recovery.

## Configurable gateway and worker autoscaling

Hosted gateways require the `multi-model-llm-text-redis` Secret with `LLM_TEXT_REDIS_URL=rediss://...` (TLS verified). Use the same Redis instance and `LLM_TEXT_REDIS_NAMESPACE` across gateway replicas, including overlapping revisions; configure a non-evicting security store. Redis provides shared public rate limits and peer lockout. GPU workers and the optional CPU mock worker do not mount Redis. Local offline quickstart remains Redis-free.

Set these deployment-shell settings for each entrypoint; the default for every component is min=0 and max=1.

| Component | Environment prefix |
|---|---|
| Gateway | `LLM_TEXT_GATEWAY_` |
| Qwen | `LLM_TEXT_QWEN_` |
| Ornith | `LLM_TEXT_ORNITH_` |
| Nanbeige | `LLM_TEXT_NANBEIGE_` |
| Muse | `LLM_TEXT_MUSE_` |

Append `MIN_CONTAINERS` or `MAX_CONTAINERS` to the prefix. Values must satisfy 0 ≤ min ≤ max ≤ 100 and max ≥ 1. Keep minimum zero unless explicitly authorizing warm-container costs. Deploy with the desired settings or use Modal autoscaler settings for an existing function. Verify effective settings and overrides using:

```bash
modal function autoscaler settings \
  Multi-Model-LLM-Text-AI-Inference/llm_text_cpu_gateway \
  --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT --json
```

Before increasing replicas, validate the actual ingress identity, Redis TLS and eviction policy, shared namespace, provider quotas and PostgreSQL connection capacity. Local multi-instance tests do not establish hosted multi-replica acceptance. HTTP audit and in-flight accounting remain per process; authenticated inference has no application-level quota.

## Deployment configuration and portability

The CPU-only Secret helper optionally accepts a TLS Redis URL. Local demo port is configurable with `LLM_TEXT_LOCAL_PORT` (default 8000); it remains loopback-only.


The default deployment remains the four pinned reference profiles on L40S; configuration overrides are not evidence of compatibility on alternate hardware. A fork or installation does not need the original author's account. Select your own Modal profile/environment, PostgreSQL database, Redis instance and owner token. Use `LLM_TEXT_GATEWAY_APP_NAME`, `LLM_TEXT_{QWEN,ORNITH,NANBEIGE,MUSE}_APP_NAME`, `LLM_TEXT_{QWEN,ORNITH,NANBEIGE,MUSE}_WEIGHTS_VOLUME`, `LLM_TEXT_AUTH_SECRET_NAME`, `LLM_TEXT_DATABASE_SECRET_NAME` and `LLM_TEXT_REDIS_SECRET_NAME` to override resource names. The gateway and corresponding workers must agree on their app names and worker environments; durable jobs retain their original route identity. Do not change bindings while jobs are unresolved. Names are validated; weights volumes must already exist. Secrets are not created automatically.

See [.env.example](../.env.example) for the supported deployment-only resource values. Each canonical GPU component accepts `GPU`, `CPU`, `MEMORY_MIB`, `TIMEOUT_SECONDS` with its `LLM_TEXT_<COMPONENT>_` prefix. Qwen also accepts `STARTUP_TIMEOUT_SECONDS`; Qwen and Nanbeige accept `SCALEDOWN_SECONDS`. The qualified runtime uses a single GPU; the deployment option is not a promise of multi-GPU, alternate quantization or alternate-engine support. GPU automatic retries remain disabled. CPU gateway timeout must exceed the configured chat deadline by at least 30 seconds. The local loopback ports and pinned artifact paths are internal container contracts.

For canonical llama.cpp workers, configure `CONTEXT_SIZE`, `GPU_LAYERS`, `THREADS`, `BATCH_SIZE` and `UBATCH_SIZE` with the same prefix. Context 0 selects native context except for the Nanbeige native worker, which keeps a 16K maximum and defaults to 16384; GPU layers accept an integer or `auto`. Micro-batch size must not exceed batch size. Strata stays on its pinned single-runtime text-only command; unsupported engine switches are not exposed. Operators must validate resource adequacy and runtime compatibility for their own configuration. Changing settings does not change the historical benchmark.

GPU metrics report an observed device name from the runtime (without the NVIDIA prefix), or null if observation is unavailable. The notebook template accepts `EXPECTED_GPU_BY_MODEL`, a mapping of model IDs to expected observed device names, defaulting to the L40S reference; unknown or mismatched identity is not accepted as verified.

Remote GPU PostgreSQL connections require an explicit TLS mode (`require`, `verify-ca` or `verify-full`). System database names remain prohibited; supply any operator-specific archived/denied names via `LLM_TEXT_GPU_DENIED_DATABASES` (comma-separated) in both gateway and worker shells. Existing users must preserve their own denylist when upgrading. PostgreSQL schema revision and fenced durable identity checks remain mandatory. GPU URLs use an explicit host, user, password and database, not query overrides of their identity. The non-secret gateway settings listed below are forwarded from the deployment shell; credentials are mounted only through Secrets.

## Gateway security configuration

Anonymous/public pre-auth protection (not a quota on authenticated inference) can be configured through `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (default `120`) and `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (default `2000`). Optional sanitized access audit uses `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` plus `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (default `120`); configure INFO log collection separately. See [.env.example](../.env.example), [Security](SECURITY.md), and [Token rotation](TOKEN_ROTATION.md). With Redis, these limits apply across the deployment; the legacy PER_PROCESS variable names the shared total limit in hosted mode.

### Additional CPU gateway safety settings

All settings below are CPU-local and may be tuned for the operator's measured PostgreSQL and ingress topology. No defaults imply a production SLA:

| Variable | Default | Behavior |
|---|---:|---|
| `LLM_TEXT_TRUSTED_PROXY_CIDRS` | empty | Comma-separated, explicitly trusted **socket** proxy CIDRs; do not enable on Modal before verifying ASGI client-scope behavior |
| `LLM_TEXT_MAX_INFLIGHT_REQUESTS` | legacy | Accepted for compatibility; in-flight count is metrics-only, not an admission ceiling |
| `LLM_TEXT_MAX_INFLIGHT_REQUESTS_PER_PEER` | legacy | Accepted for compatibility; no per-peer in-flight admission ceiling |
| `LLM_TEXT_REQUEST_BODY_TIMEOUT_SECONDS` | 30 | Body-stream read deadline; HTTP 408 on expiry |
| `LLM_TEXT_CHAT_WAIT_SECONDS` | 240 | Total chat response deadline (10–240 seconds); gateway timeout 300 seconds |
| `LLM_TEXT_POSTGRES_POOL_SIZE` | 5 | SQLAlchemy PostgreSQL pool connections per process |
| `LLM_TEXT_POSTGRES_MAX_OVERFLOW` | 5 | Additional PostgreSQL connections per process |
| `LLM_TEXT_POSTGRES_POOL_TIMEOUT_SECONDS` | 5 | Wait for a pool connection |
| `LLM_TEXT_POSTGRES_STATEMENT_TIMEOUT_MS` | 30000 | PostgreSQL server-side statement timeout |
| `LLM_TEXT_POSTGRES_LOCK_TIMEOUT_MS` | 5000 | PostgreSQL server-side lock wait timeout |

The local Uvicorn entry point preserves raw socket peers with `proxy_headers=False`. A separate reverse proxy **must** append or replace `X-Forwarded-For` before trusted CIDRs can safely be enabled. SQLAlchemy pool/operational errors respond HTTP 503 with `Retry-After: 2`, without raw SQL or tokens. On an uncertain POST outcome, recover the original request by `request_id` before any new submission. This implementation has **no complete request-execution timeout or application-imposed GPU concurrency quota**. See [Security](SECURITY.md) for caveats.

The rotation helper only changes an operator-managed private `.env` file; it does **not** synchronize provider Secrets or automatically make those variables available to the gateway. Use the correct secret management/deployment mechanism to apply them.

## Modal CPU-only Secret provisioning (opt-in)

The gateway reads `LLM_TEXT_API_BEARER_TOKEN` as the owner credential. For an existing installation, stage the same owner token under the canonical key in the authentication Secret before deploying the updated gateway; preserve all other keys and keep rollback configuration until read-only acceptance. A name migration is not token rotation.

The App in `modal_app.py` mounts authentication and database Secrets, default names `multi-model-llm-text-auth` and `multi-model-llm-text-postgresql`. The authentication Secret contains `LLM_TEXT_API_BEARER_TOKEN`, optional `LLM_TEXT_CLIENT_KEY_HASHES_JSON` and `LLM_TEXT_MODE=mock`. The database Secret contains only `LLM_TEXT_DATABASE_URL`, a PostgreSQL psycopg connection string. The helper also accepts an optional TLS Redis URL to provision the gateway-only Redis Secret; otherwise create it separately. There is **no** GPU, Hugging Face or database migration credential in the CPU gateway function. The deployed CPU gateway and remote worker were validated separately from repository CI; CI does not deploy Modal.

Create a private, owner-only `0600` file with the authentication and database keys. Include `LLM_TEXT_REDIS_URL` for optional third Secret provisioning, or create it separately before deploying. Do not include `LLM_TEXT_MIGRATION_DATABASE_URL` in that file; migrate from a separate private environment first. Review the exact Modal profile and environment yourself before `--apply`:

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

For a stuck individual attempt, use `reconcile --job-id JOB_UUID --run-id RUN_UUID` first as a dry run, then with `--apply` if appropriate. It only marks the named stale attempt uncertain; it never spawns or retries a GPU run.
