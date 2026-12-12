# Validation and reproducibility

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](VALIDATION.vi.md)

## Source revisions

Validation results apply to the source revision and configuration actually tested.

Use `git rev-parse HEAD` to identify your checkout and `git rev-parse v1.0.0^{commit}` to identify the release revision. The version badge is static; CI checks that it matches `VERSION` and `pyproject.toml`.

[v1.0.0 source and release notes](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0).

## Automated validation

The [CircleCI configuration](../.circleci/config.yml) defines the `cpu-validation` workflow, covering Python 3.11/3.12, isolated PostgreSQL integration and a clean CPU quickstart. [GitHub Actions](../.github/workflows/ci.yml) supports manual validation. Verify results against the tested SHA; a historical result does not certify another revision.

### Verify CI for your revision

Check the CircleCI workflow for the commit you are using. Match its source SHA to your checkout or tag and review the job status and artifacts.

For local verification, see [reproducibility](#reproduce-the-results) and [acceptance criteria](#cpu-validation-criteria).

## GPU evaluation

The [recorded 16-job comparison](BENCHMARK.md#recorded-four-model-comparison) reports a separate historical single-turn L40S measurement. A separate production run completed 36/36 jobs (16 single-turn and 20 continuous-talk), with matching reported runtime identity and natural stop. See the [recorded CSV](data/gpu-comparison-36jobs.csv). Separate functional GPU checks are summarized below. Another historical run completed 36/36 jobs with 21,907 tokens; see the [historical CSV](data/gpu-comparison-fresh-36jobs.csv) and benchmark methodology.

The 13 December 2026 live Kaggle comparison on NVIDIA L40S completed 36/36 jobs (16 single-turn and 20 dialogue turns across four models), totaling 21,700 tokens (5,405 input and 16,295 output) in 20 min 17 s. All jobs were fresh submissions, ended naturally and reported matching runtime identity. Applicable telemetry coverage was 270/270 core and 585/585 extended.

GPU measurements describe the tested model revisions, quantization formats, inference backends and hardware configurations. Release-specific automated tests are reported separately through CircleCI; see the benchmark methodology for the scope of the recorded GPU results.

- [Benchmark methodology](BENCHMARK.md): how to interpret latency, runtime reuse and sampled GPU memory.
- [Remote CPU validation](#optional-remote-cpu-validation): functional validation procedure.

## Reproduce the results

From a clean checkout use Python 3.11/3.12 and the CPU setup in [Deployment](DEPLOYMENT.md). Run the offline tests, lint and structure checks; no GPU or model weights are needed. Live cross-process PostgreSQL tests require an **isolated** PostgreSQL 15 test database with Alembic migrations. Record commit SHA, dependency versions and CI run.

Record case IDs, model revisions and generation settings alongside GPU measurements. Record dependency versions alongside the tested source revision, for example with `python -m pip list --format=freeze`. This describes the tested environment, not a lockfile.

- Use the [notebook template](../notebooks/gpu_api_comparison.ipynb) with your own authenticated gateway. The downloaded template starts in network-free preview and only plans jobs; notebook section 1 describes the workload options. The recorded Kaggle run used explicitly selected live mode.
- Use the [PostgreSQL integration tests](../tests/test_postgresql_live.py) with an isolated test database.
- Follow the [deployment guide](DEPLOYMENT.md) and [model terms](../MODEL_LICENSE.md) before configuring GPU inference.

Recorded GPU results are scoped functional evidence, not a general quality, throughput or availability guarantee.

## Capabilities and verification

| Capability | Evidence | Result |
|---|---|---|
| CPU FastAPI, authentication and strict schemas | Offline unit/integration tests | Checked |
| Shared PostgreSQL durable jobs, idempotency and fencing | Python 3.11/3.12 + PostgreSQL 15 in CI | [Verify CI for the source revision](#verify-ci-for-your-revision) |
| Authenticated inference without application-imposed quotas | [Current usage policy](USAGE_POLICY.md) and admission regression tests | Checked |
| Safe CPU mock quickstart | README curl example and automated tests | Synthetic results only |
| GPU comparison notebook | Jupyter kernel and simulated HTTP | Preview, preflight, display and simulated CSV export checked; [36 recorded production jobs](BENCHMARK.md) including 20 continuous-talk turns |
| Optional Modal CPU mock worker | [Remote CPU validation](#optional-remote-cpu-validation) | One remote synthetic call completed |
| Private L40S GPU inference | Four canonical profiles in the model catalog | Text generation verified; not quality/throughput |
| Output quality, throughput under load and actual USD costs | Require separate evaluation | Not verified |
| Multi-gateway distributed HTTP guards and production SLA | Atomic Redis integration tests; hosted ingress and autoscaling require separate validation | Hosted deployment not qualified |

## Shared gateway validation

Functional gateway validation completed authenticated HTTPS text generation on all four canonical GPU routes. Each returned HTTP 200, a completed durable result matching SSE, and successful provider settlement. Nanbeige Q8 qualified provisional streaming; the other three routes qualified buffered SSE. A separate Nanbeige integration check demonstrated warm reuse across three independent invocations and valid native structured output. These checks are scoped smoke and integration results, not a general quality, cost, throughput or production-SLA claim.

## Operational limits

Output quality, throughput under load, actual USD cost and production SLA are not established. Hosted rate limits and peer lockout share Redis; audit counters and in-flight accounting remain process-local and metrics-only. Remote GPU heartbeat leases, application-layer result encryption and automatic retention are not implemented. Catalog metadata does not establish GPU readiness. See [security](SECURITY.md) and [operations](OPERATIONS.md).

## CPU validation criteria

**Offline verification:**  `PYTHONPATH=src pytest -q`, `python -m compileall -q src scripts tests modal_app.py`, `python scripts/check_structure.py`; dry-run deployment/rotation helpers with private `0600` fixtures. Test GET public health and catalog without tokens; verify authenticated owner/client isolation, 3-strike lockout, pre-auth ceilings, input validation, audit output redaction and per-model config allowlists.

**GPU API notebook.** The notebook submits real inference jobs to configured private GPU gateways when live mode is enabled. CI checks the request, recovery and result-validation paths with HTTP fixtures and blocked sockets.

**Database acceptance:** with a separately configured PostgreSQL 15+ service, install `.[postgres,dev]`, back up any existing database, configure the private LLM_TEXT_MIGRATION_DATABASE_URL per [Deployment](DEPLOYMENT.md), run `python -m alembic -c db/alembic.ini upgrade head` and `python -m alembic -c db/alembic.ini current --check-heads`, then set `LLM_TEXT_TEST_POSTGRESQL_URL` and run tests. The expected revision is `20261212_0004`; upgrading from `20261116_0001` adds two indexes and nullable execution-route identity fields without deleting rows or guessing historical routes. Confirm the schema guard rejects missing indexes/unique constraints and the older revision. Check cross-process idempotency, model capacity, operator recovery fencing, quota windows and retention dry-run/apply. No SQLite-only result certifies PostgreSQL readiness.

**Operator acceptance:** inspect `snapshot`, `reconcile`, `purge` and `purge-windows` without `--apply`; verify that expired quota windows alone are eligible for bounded deletion and current daily windows remain intact. `recover-queued` must require an exact aged, never-claimed run ID and must not replay an uncertain run or spawn a provider worker. Verify token fencing and that no idempotent replay causes automatic re-dispatch. Production entrypoints must reject SQLite and incorrect database revisions; local-only quickstart may use SQLite. For a hosted gateway, verify that replicas share the Redis namespace for public request limits and peer lockout. HTTP metrics, in-flight accounting and audit remain process-local. Validate the deployed ingress and autoscaler separately from the local Redis and PostgreSQL integration tests. See [runtime security](SECURITY.md). Migration, Secrets and deployment require the exact approved workspace, private URLs and account budgets. `verify_cpu_gateway.py` performs **GET-only** requests without redirects or GPU calls.

## Optional remote CPU validation

With a remote CPU mock worker, verify HTTP 202, a completed job with a persisted matching call ID, HTTP 200 on identical replay without another worker call, and HTTP 409 on conflicting replay. This check does not qualify GPU or multi-replica operation.

**Scope:** The checks above qualify CPU behavior. The shared gateway section summarizes functional GPU results. Output quality, production multi-replica load, actual USD costs and publication require separate evidence.

**GPU notebook:** See [measurement methodology](BENCHMARK.md); live execution is needed to collect new results.
