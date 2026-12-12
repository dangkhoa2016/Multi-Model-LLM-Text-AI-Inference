# Changelog

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](CHANGELOG.vi.md)

## v1.0.0

### Gateway and runtimes

- Self-hosted FastAPI with durable jobs and text Chat Completions; SQLite CPU mock by default, shared PostgreSQL for Modal GPU inference.
- Client-scoped Bearer authentication, idempotency, claim fencing, GET-only recovery and stale-run reconciliation without automatic uncertain execution replay.
- Four canonical L40S profiles: Qwen UD-IQ4_XS (Strata), Ornith, Nanbeige and Muse Q8_0 (llama.cpp). Persistent runtimes reuse engines.
- Nanbeige Q8 supports qualified 16K context, provisional SSE and registered finance-plan grammar; other routes use buffered SSE.
- No application-imposed authenticated inference quotas; pre-auth protection and provider limits remain.
- Redis-backed public request rate limits and peer lockout shared across hosted gateway replicas; deployment-configurable gateway and per-model worker container limits.
- Configurable deployment resources and runtime parameters, provider-neutral PostgreSQL guards and observed GPU identity. Published GPU measurements use NVIDIA L40S.
- Optional PostgreSQL job lifecycle and native engine telemetry; missing measurements remain unavailable, with no backfill of historical results.

### Documentation

- Bilingual API, deployment, security, operations and licensing guides; MIT source, separate model/runtime terms.

### Validation

- [L40S benchmark](docs/BENCHMARK.md): 13 December 2026 live results: 36/36 jobs, 21,700 tokens; historical measurements are distinguished in the guide.
- [Validation guide](docs/VALIDATION.md) and [reproducibility](docs/VALIDATION.md#reproduce-the-results) describe CPU/PostgreSQL and GPU validation scope. No general quality, throughput, cost or production SLA guarantee.
