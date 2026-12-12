# Troubleshooting — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](TROUBLESHOOTING.vi.md)


| Symptom | Safe check | Remedy |
|---|---|---|
| Gateway refuses startup on PostgreSQL | Inspect Alembic revision `20261212_0004`, required indexes/unique constraints and the migration writer connection offline | Back up the database, run reviewed `alembic upgrade head`; do not bypass version checks or stamp an unknown schema |
| HTTP 401 | Confirm the intended client's private token and deployed Secret; do not disclose it in logs | Stage a replacement, reload and verify a protected GET |
| HTTP 429 lockout | Wait the `Retry-After` interval | Stop probing bad credentials; per-peer lockout is separate from DB quota |
| HTTP 429 pre-auth throttling | Check `Retry-After`, gateway-local per-peer/process counters and ingress IP handling; authenticated inference has no DB quota | Wait the supplied delay; keep pre-auth security protections intact |
| HTTP 503 database capacity | Inspect PostgreSQL availability, pool and statement timeouts without logging credentials | Respect `Retry-After`, restore database capacity, and reconcile the original request ID before another submission |
| Lost POST response | GET `/v1/jobs/by-request/{request_id}` with original client's credential | If retained, reuse its job ID; never generate a new UUID automatically |
| Job remains `queued` after dispatcher failure | Recover its original request ID and confirm the run has **never** been claimed; review operator dry-run `recover-queued --job-id JOB_UUID --run-id RUN_UUID` | For an eligible CPU mock only, explicitly approve `--apply` after the age threshold; never auto-dispatch, replay uncertain runs or spawn a provider |
| `dispatch_uncertain` / `execution_uncertain` | Run the **read-only** operator `snapshot` / `reconcile` commands | Investigate provider or process logs; apply classification manually if warranted, no blind retries |
| Failed worker attempt | Confirm `failed`, latest attempt number and owning client | Explicit POST retry only; maximum attempts enforced |
| CPU mock returns synthetic text | Inspect `mock=true`, `result.synthetic=true` | This is expected; do not treat it as a financial answer |
| `/health` works but jobs fail | `GET /health` has no DB/GPU readiness guarantee | Check protected metrics, PostgreSQL schema and credentials separately |

Neither deployment helper nor operator CLI starts a GPU. Any real provider deployment must be explicitly selected and separately verified.
