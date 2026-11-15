# Deployment — English

[Tiếng Việt](DEPLOYMENT.vi.md)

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

## Modal CPU boundary (not yet acceptance-tested)

`modal_app.py` declares a CPU gateway and an opt-in CPU mock worker, without any GPUs or model volumes. It is provided for later CPU readiness review, not as a verified deployment recipe. Before *any* deployment, independently confirm the correct Modal workspace/profile/environment, Secret names, PostgreSQL URL, tenant account, SDK syntax, privacy policy and payment/budget limits. Keep tokens out of CLI arguments and Git. Avoid `modal deploy` until the operator has explicitly authorized a specific environment. The default `LLM_TEXT_MODE=mock` executes only local synthetic CPU work. An explicit `modal-cpu-mock` mode is implemented for a separately authorized remote CPU worker; live Modal dispatch has not been verified. `modal-gpu` remains unsupported.

## GPU boundary

No GPU function is defined. Do not start/download/stage checkpoints or enable background schedules. Qwen's proposed L40S 48 GB + **hard 96 GiB RAM** trial is a future separately approved benchmark. Full GPU worker acceptance, distributed quotas, billing limits, and rollback remain mandatory.

## Gateway security configuration

Pre-auth process-local limits can be configured through `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (default `120`) and `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (default `2000`). Optional sanitized access audit uses `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` plus `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (default `120`); configure INFO log collection separately. See [.env.example](../.env.example), [Security](SECURITY.md), and [Token rotation](TOKEN_ROTATION.md). These local limits are not sufficient for multiple public gateway replicas without shared edge/Redis controls.

The rotation helper only changes an operator-managed private `.env` file; it does **not** synchronize provider Secrets or automatically make those variables available to the gateway. Use the correct secret management/deployment mechanism to apply them.

## Modal CPU-only Secret provisioning (opt-in)

The App in `modal_app.py` mounts **two distinct existing Secrets**, named `multi-model-llm-text-auth` and `multi-model-llm-text-postgresql`. The authentication Secret contains `LLM_TEXT_OWNER_TOKEN`, optional `LLM_TEXT_CLIENT_KEY_HASHES_JSON` and `LLM_TEXT_MODE=mock`. The database Secret contains only `LLM_TEXT_DATABASE_URL`, a PostgreSQL psycopg connection string. There is **no** GPU, Hugging Face or database migration credential in the CPU gateway function. Modal CPU deployment has not been executed by this repository's tests.

Create a private, owner-only `0600` file with these keys. Do not include `LLM_TEXT_MIGRATION_DATABASE_URL` in that file; migrate from a separate private environment first. Review the exact Modal profile and environment yourself before `--apply`:

```bash
PYTHONPATH=src python scripts/deployment/create_modal_secrets.py --env-file /secure/llm-text-gateway.env
# Explicit opt-in, creates missing Secrets; never overwrites existing Secrets:
PYTHONPATH=src python scripts/deployment/create_modal_secrets.py \
  --env-file /secure/llm-text-gateway.env \
  --profile YOUR_MODAL_PROFILE --environment YOUR_MODAL_ENVIRONMENT --apply
# Only after confirming the target environment and the PostgreSQL schema:
modal deploy modal_app.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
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

The Modal App also defines a **CPU-only** worker function named `llm_text_cpu_mock_job_worker`. It mounts the database Secret, **not** the Bearer-token Secret, and accepts only a run ID plus claim token. It does not load or download models. A separately controlled update to the authentication Secret may set `LLM_TEXT_MODE=modal-cpu-mock` after CPU gateway deployment has been accepted. **Do not enable that mode during initial provisioning**: the provided Secret creation helper only stages `mock`. Provider execution of the CPU worker can incur charges. The gateway's lost-acknowledgment behavior is fail-closed: `dispatch_uncertain` retains admission capacity, does not spawn again and must be reconciled by the operator. No mode in this repository can start a GPU.
