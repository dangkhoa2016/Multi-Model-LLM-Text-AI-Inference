# Architecture — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](ARCHITECTURE.vi.md)


```mermaid
flowchart TD
    C["Trusted clients: curl, notebooks, applications"] --> G["FastAPI Gateway: auth, idempotency, routing"]
    G --> M["CPU mock: synthetic, default"]
    G -.-> S[("Local SQLite")]
    G -.-> P[("PostgreSQL: shared job ledger")]
    subgraph W["Private Modal GPU workers"]
        Q["Qwen - Strata"]
        O["Ornith - llama.cpp"]
        N["Nanbeige - llama.cpp"]
        U["Muse - llama.cpp"]
    end
    G --> Q
    G --> O
    G --> N
    G --> U
    Q -.-> P
    O -.-> P
    N -.-> P
    U -.-> P
```

The current source provides a **multi-model FastAPI inference gateway, security controls and durable jobs**. Clients call FastAPI through public metadata GETs or authenticated async jobs. API model aliases map to fixed model IDs; no aliases are dynamically changed. SQLAlchemy stores job metadata, SHA-256 input/config digests and owner identity. Completed inference results are persisted in `runs.result_json` and metrics in `runs.metrics_json`: synthetic CPU mock output in local SQLite (or configured PostgreSQL), and real GPU-generated text in the shared private PostgreSQL job ledger. **Raw prompt fields are not saved in job records**, but a model may repeat submitted text in its stored response. CPU mock returns an explicitly synthetic message. There is no application-layer result encryption or automatic job-result expiration; see [Security](SECURITY.md).

The CPU deployment uses one Modal App with a FastAPI CPU Gateway, PostgreSQL job ledger and a separate opt-in synthetic CPU worker. Private L40S GPU deployments use model-specific workers and weight volumes, but **one shared PostgreSQL** job ledger. `/health` checks CPU gateway liveness. Production scheduling and remote worker heartbeat remain unqualified.

In canonical `modal` mode, public `GET /v1/models` reflects `LLM_TEXT_ENABLED_MODELS` (up to four primary IDs); mock and legacy modes retain the three-ID compatibility catalog. The gateway routes by the request JSON `model` and persists worker environment/app/function identity per attempt in one shared PostgreSQL. Clients replay independent message histories per model; there is no persistent server-side conversation memory. The four canonical models use Strata (Qwen UD-IQ4_XS) or llama.cpp (Ornith, Nanbeige and Muse Q8_0). Private E2E receipts apply to the exact recorded configurations, not every deployment. See the [model catalog](MODEL_CATALOG.md) for artifacts/runtimes and the [validation guide](VALIDATION.md) for evidence boundaries. The alias `finance_assistant` is a sample mapping, **not** a quality-based model recommendation.

The gateway directly dispatches requests to model-specific GPU workers; PostgreSQL stores execution state and ownership rather than scheduling GPUs. Gateway and workers share the job ledger for idempotency, claim fencing and results. Container-local runtimes can be reused while workers remain active; not every request is guaranteed warm. See [async reliability](#job-lifecycle-and-recovery) and [benchmark](BENCHMARK.md).

Separation of concerns: Rails authenticates workspace users, resolves Tags, validates query plans, executes its own approved ActiveRecord filters and aggregates BigDecimal reports; this API never issues SQL to Rails. OCR is a separate service; unverified OCR amounts never enter authoritative reports.

## Design decisions and boundaries

- SQLite is for single-process local use. PostgreSQL coordinates durable execution and ownership; legacy quota-window data is retained for compatibility, not admission.
- Hosted gateways share Redis public rate limits and authentication lockout; PostgreSQL remains the durable job ledger. GPU workers do not mount Redis credentials. Set container bounds at deployment.
- Before opening a deployment, review pinned model/runtime licenses, compute budgets, backups, retention, trusted ingress, distributed pre-authentication protection and rollback. See [deployment](DEPLOYMENT.md) and [security](SECURITY.md).
- Scoped GPU runtime checks do not establish general quality or production readiness.

## Job lifecycle and recovery

CPU mock: PostgreSQL/SQLite metadata (owner, request ID, idempotency key, digests, resolved immutable model IDs, synthetic result), unique constraints on `(client_id, request_id)` and `(client_id, idempotency_key)`, transactional client/model row locks for PostgreSQL idempotency and claim coordination, without usage quotas. Replays return the same job; conflicting submissions return 409. GET by-request recovers a missing POST response. A mock run uses claim-token-fenced conditional start/finish transitions; this is not a remote GPU worker lease protocol. Raw prompts are not stored. For local SQLite use a single process.

CPU execution includes attempt records, claim fencing, uncertain-state classification, explicit confirmed-failure retries, stale inspection and terminal retention. Private GPU deployments share claim fencing and durable job identity through PostgreSQL, without application-level daily admission reservations. Remote leases, heartbeat, actual USD budgeting and safe cancellation remain unqualified. The default `mock` mode runs synthetic CPU work inside the Gateway. The optional `modal-cpu-mock` mode uses a remote worker with fenced start/finish, durable `modal_call_id` and idempotent replay without another worker invocation. See [remote CPU validation](VALIDATION.md#optional-remote-cpu-validation). Remote mode is opt-in. GPU modes require explicit opt-in. See the [validation guide](VALIDATION.md) for deployment evidence.

## Durable CPU run lifecycle

PostgreSQL admission holds a client lock, then model locks in sorted order. Each run attempt has a unique `(job_id, model_id, attempt_count)`, one claim token, distinct dispatch and execution timestamps, and an optional provider call ID. A worker must win a conditional database update for both start and finish; a stale or guessed claim token cannot complete a run. A run with uncertain dispatch or execution is not treated as confirmed failure. The authenticated, job-owner-scoped POST retry route is `/v1/jobs/{job_id}/runs/{run_id}/retry`, and only the latest **confirmed failed** run may be retried. The legacy `LLM_TEXT_MAX_RETRY_ATTEMPTS` setting is not an active inference admission quota. The default local CPU mock completes synchronously; an opt-in remote **Modal CPU mock** worker exercises the durable job contract; this does not establish distributed production load behavior. Private GPU workers use fenced claims. Remote heartbeat leases remain unimplemented. The operator reconcile script only marks overdue work uncertain. Retention purge excludes all uncertain jobs.

PostgreSQL cross-process concurrency regression tests are configured in CircleCI with an isolated PostgreSQL 15 service, but the local SQLite test suite alone does not validate production infrastructure. No inference is started by the tests.
