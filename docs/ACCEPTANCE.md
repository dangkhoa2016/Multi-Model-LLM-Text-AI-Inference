# CPU gateway acceptance criteria — English

[Tiếng Việt](ACCEPTANCE.vi.md)

**Offline verification:** `PYTHONPATH=src pytest -q`, `python -m compileall -q src scripts tests modal_app.py`, `python scripts/check_structure.py`; dry-run deployment/rotation helpers with private `0600` fixtures. Test GET public health and catalog without tokens; verify authenticated owner/client isolation, 3-strike lockout, pre-auth ceilings, input validation, audit output redaction and per-model config allowlists.

**Database acceptance:** with a separately configured PostgreSQL 15+ service, install `.[postgres,dev]`, run `alembic upgrade head` and `alembic current --check-heads`, then set `LLM_TEXT_TEST_POSTGRESQL_URL` and run tests. Check two independent processes submitting the same request/key produce **one** job; test concurrent client/model/day/poll quotas and stale transitions. No local SQLite-only result certifies PostgreSQL readiness.

**Operator acceptance:** inspect `snapshot`, `reconcile` and `purge` without `--apply`; explicitly verify that uncertain jobs cannot retry or be purged and that stale token claims cannot finish. Migration, Secret provisioning and deployment must use exact approved workspace, private URLs and account budgets. `verify_cpu_gateway.py` checks **GET-only** with no redirects, never GPU.

**Not in scope:** launching Modal functions, GGUF downloads, GPU inference, token/VRAM measurements, provider billing guarantees and release publication. Those require separate approval and recorded evidence; the catalog marks candidates as configured, not verified.
