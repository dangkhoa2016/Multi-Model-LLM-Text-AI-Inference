# Architecture decisions

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](DECISIONS.vi.md)

## Accepted source scope — 1.0.0

Version 1.0.0 provides a CPU-first FastAPI gateway with strict schemas, candidate model metadata, per-client Bearer authentication, PostgreSQL-backed durable jobs, idempotency and a synthetic CPU mock. Historical quota-window records are retained for compatibility but do not restrict authenticated inference. SQLite remains limited to single-process local development. An optional Modal CPU mock worker completed one controlled synthetic request, after which the gateway was returned to `mock`. Separately, real private L40S E2E text generation completed for four primary model configurations (Qwen, Ornith Q6_K, Nanbeige Q6_K, Muse Q8_0) and two optional Ornith/Nanbeige Q8_0 variants. Those recorded requests confirm GPU execution, not model quality, throughput under load or production readiness; see the [qualification matrix](QUALIFICATION_MATRIX.md).

## Deliberate safety boundaries

The source does not authorize GPU costs or production deployment. Upstream model weights and inference engines have independent licensing requirements. There is no distributed HTTP rate limiter, verified remote GPU lease/heartbeat recovery, automatic prompt encryption or automatic job retention. The authenticated Rails application remains responsible for accessing and calculating financial data.

## Decisions requiring separate approval

Before deploying a new GPU instance or opening public ingress, review exact model revisions and licenses, hardware/compute budgets, backups and retention, worker lifecycle, trusted ingress identity, distributed pre-auth protection and rollback. Publication or a catalog entry alone does not qualify a different deployment; the recorded six private L40S E2E configurations are described in the [qualification matrix](QUALIFICATION_MATRIX.md).
