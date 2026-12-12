# Release notes

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](RELEASE_NOTES.vi.md)

## v1.0.0

Initial release of a self-hosted, multi-model text inference gateway for applications that need authenticated inference, durable asynchronous jobs and independent GPU runtimes.

[Changelog](CHANGELOG.md)

## Inference API

- FastAPI text generation jobs and OpenAI-compatible text Chat Completions, with model selection per request and validated generation options.
- Public model catalog and authenticated model details, with client-scoped job access. See the [API contract](docs/API_CONTRACT.md).

## Model runtimes

- Four canonical profiles: Qwen3.8-Flash-Next UD-IQ4_XS (Strata); Ornith-1.5-35B-A3B, Nanbeige4.3-33B and Muse-Glimmer-30B Q8_0 (llama.cpp).
- Persistent engine reuse within each model worker container; independently configurable model resources and runtime settings.

## Streaming and structured output

- Buffered SSE for text generation; optional PostgreSQL-backed provisional SSE for Nanbeige Q8.
- Nanbeige Q8 supports the tested 16K context configuration and registered finance query-plan JSON schema with native grammar enforcement. This is a scoped structured-output capability, not unrestricted JSON-schema support.

## Reliability and security

- PostgreSQL-backed durable jobs, idempotent submission, claim fencing, bounded chat deadlines, GET-only recovery and scoped stale-run reconciliation without automatic replay of uncertain executions.
- Client-scoped Bearer authentication and job ownership; hosted gateway replicas share Redis-backed public rate limits and authentication lockout with TLS and fail-closed behavior.

## Observability and deployment

- Optional job lifecycle and native engine telemetry, including engine-reported reading/writing rates, llama.cpp TTFT/TPOT, runtime startup and sampled GPU memory. Unsupported measurements remain unavailable.
- Local SQLite CPU mock for integration without GPU or cloud credentials; private Modal GPU deployment with shared PostgreSQL and gateway Redis. Gateway and model-worker autoscaling are independently configurable.

## Validation

The 13 December 2026 live NVIDIA L40S comparison completed 36/36 jobs across four models, totaling 21,700 tokens in 20 min 17 s, with natural stops and matching reported runtime identity. Applicable telemetry coverage was 270/270 core and 585/585 extended. These measurements describe the tested configurations, not general model quality, load throughput, cost or a production SLA.

See [validation and reproducibility](docs/VALIDATION.md) and [benchmark results and methodology](docs/BENCHMARK.md). Automated validation is scoped to the tested source revision.

## Documentation and license

Start with the [CPU quickstart](docs/CLIENT_INTEGRATION.md#quickstart-with-curl), [architecture](docs/ARCHITECTURE.md) and [GPU deployment guide](docs/DEPLOYMENT.md#gpu-boundary). Bilingual documentation covers integration, security, operations and configuration. Original source is [MIT-licensed](LICENSE); [upstream model and runtime terms](MODEL_LICENSE.md) apply separately.
