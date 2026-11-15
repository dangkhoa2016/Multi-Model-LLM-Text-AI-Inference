# Troubleshooting — English

[Tiếng Việt](TROUBLESHOOTING.vi.md) · [Operations](OPERATIONS.md)

| Symptom | Safe check | Remedy |
|---|---|---|
| Gateway refuses startup on PostgreSQL | Inspect the Alembic version, required tables and migration writer connection offline | Back up the database, run reviewed `alembic upgrade head`; do not bypass version checks or stamp an unknown schema |
| HTTP 401 | Confirm the intended client's private token and deployed Secret; do not disclose it in logs | Stage a replacement, reload and verify a protected GET |
| HTTP 429 lockout | Wait the `Retry-After` interval | Stop probing bad credentials; per-peer lockout is separate from DB quota |
| HTTP 429 quota | Review per-client jobs/day, model-runs/day, polls/minute or pending model work | Reduce work or wait; never delete uncertain jobs to evade limits |
| Lost POST response | GET `/v1/jobs/by-request/{request_id}` with original client's credential | If retained, reuse its job ID; never generate a new UUID automatically |
| `dispatch_uncertain` / `execution_uncertain` | Run the **read-only** operator `snapshot` / `reconcile` commands | Investigate provider or process logs; apply classification manually if warranted, no blind retries |
| Failed worker attempt | Confirm `failed`, latest attempt number and owning client | Explicit POST retry only; maximum attempts enforced |
| CPU mock returns synthetic text | Inspect `mock=true`, `result.synthetic=true` | This is expected; do not treat it as a financial answer |
| `/health` works but jobs fail | `GET /health` has no DB/GPU readiness guarantee | Check protected metrics, PostgreSQL schema and credentials separately |

Neither deployment helper nor operator CLI starts a GPU. Any real provider deployment must be explicitly selected and separately verified.
