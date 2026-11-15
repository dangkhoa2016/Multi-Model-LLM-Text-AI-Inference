# CPU gateway acceptance criteria — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](ACCEPTANCE.vi.md)


**Offline verification:**  `PYTHONPATH=src pytest -q`, `python -m compileall -q src scripts tests modal_app.py`, `python scripts/check_structure.py`; dry-run deployment/rotation helpers with private `0600` fixtures. Test GET public health and catalog without tokens; verify authenticated owner/client isolation, 3-strike lockout, pre-auth ceilings, input validation, audit output redaction and per-model config allowlists.

**GPU API notebook.** The notebook submits real inference jobs to configured private GPU gateways when live mode is enabled. CI checks the request, recovery and result-validation paths with HTTP fixtures and blocked sockets.

**Database acceptance:** with a separately configured PostgreSQL 15+ service, install `.[postgres,dev]`, back up any existing database, configure the private LLM_TEXT_MIGRATION_DATABASE_URL per [Deployment](DEPLOYMENT.md), run `python -m alembic -c db/alembic.ini upgrade head` and `python -m alembic -c db/alembic.ini current --check-heads`, then set `LLM_TEXT_TEST_POSTGRESQL_URL` and run tests. The expected revision is `20261117_0002`; upgrading from `20261116_0001` adds two indexes without deleting rows. Confirm the schema guard rejects missing indexes/unique constraints and the older revision. Check cross-process idempotency, model capacity, operator recovery fencing, quota windows and retention dry-run/apply. No SQLite-only result certifies PostgreSQL readiness.

**Operator acceptance:** inspect `snapshot`, `reconcile`, `purge` and `purge-windows` without `--apply`; verify that expired quota windows alone are eligible for bounded deletion and current daily windows remain intact. `recover-queued` must require an exact aged, never-claimed run ID and must not replay an uncertain run or spawn a provider worker. Verify token fencing and that no idempotent replay causes automatic re-dispatch. Production entrypoints must reject SQLite and incorrect database revisions; local-only quickstart may use SQLite. The source configures a single gateway process/container limit, **not** distributed rate limiting; a running deployment needs a separate read-only ingress/autoscaler acceptance check. Migration, Secrets and deployment require the exact approved workspace, private URLs and account budgets. `verify_cpu_gateway.py` performs **GET-only** requests without redirects or GPU calls.

**Remote CPU validation (separate from CI):** One authorized synthetic job received HTTP 202, completed through a remote Modal CPU worker with a persisted matching call ID, and returned the expected client-scoped response. An identical replay returned HTTP 200 without spawning another worker; a conflicting replay returned HTTP 409. The Gateway was returned to `mock`, with no GPU execution. This one-job check does not validate production multi-replica operation.

**Scope:** The checks above qualify CPU behavior. The [qualification matrix](QUALIFICATION_MATRIX.md) records the results from private GPU deployments. Output quality, production multi-replica load, actual USD costs and publication require separate evidence.
