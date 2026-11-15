# Changelog

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](CHANGELOG.vi.md)

## v1.0.0 — Multi-Model LLM Text AI Inference (2026-11-22)

- Self-hosted FastAPI CPU gateway; synthetic SQLite-backed mock is the safe default.
- Shared PostgreSQL durable asynchronous jobs, authentication and client ownership, idempotency, fencing and explicit recovery of uncertain outcomes.
- No application-imposed inference quota for authenticated requests. Pre-auth abuse protection, token lockout and physical/provider limits remain.
- Four primary private L40S GPU E2E configurations: Qwen3.8-Flash-Next UD-IQ4_XS, Ornith-1.5-35B-A3B Q6_K, Nanbeige4.3-33B Q6_K and Muse-Glimmer-30B Q8_0.
- Optional Ornith/Nanbeige Q8_0 variants also passed private L40S E2E; Q6_K defaults are unchanged.
- Bilingual README, deployment and security documents, GPU comparison notebook, model attribution, MIT source license and CPU/PostgreSQL CI.

**Scope:** E2E PASS means a real private non-mock request completed; it does not certify answer quality, throughput under load, operating cost or production multi-tenant readiness. No public GPU service is provided. See the [qualification matrix](docs/QUALIFICATION_MATRIX.md), [current policy](docs/USAGE_POLICY.md) and [GitHub release](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0).
