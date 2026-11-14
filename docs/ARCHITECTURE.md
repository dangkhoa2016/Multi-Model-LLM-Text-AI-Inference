# Architecture — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](ARCHITECTURE.vi.md)


The current source provides a **CPU-first FastAPI gateway, security controls and durable jobs**. Clients call FastAPI through public metadata GETs or authenticated async jobs. API model aliases map to fixed model IDs; no aliases are dynamically changed. SQLAlchemy stores job metadata, SHA-256 input/config digests, owner identity and synthetic result data in SQLite (offline) or PostgreSQL (after operator migration). **The raw prompt is never persisted.** CPU mock returns an explicitly synthetic message.

The CPU deployment uses one Modal App with a FastAPI CPU Gateway, PostgreSQL job ledger and a separate opt-in synthetic CPU worker. Private GPU deployments use separate L40S workers and weight volumes for Ornith, Nanbeige and Qwen, with shared PostgreSQL job state. See the [qualification matrix](QUALIFICATION_MATRIX.md) for evidence. `/health` checks CPU gateway liveness. Production scheduling and remote worker heartbeat remain unqualified.

Registry has three configured main models (Qwen3.8-Flash-Next, Ornith-1.5-35B-A3B, Nanbeige4.3-33B) and optional, disabled Muse-Glimmer-30B. Qwen uses Strata and Ornith and Nanbeige use llama.cpp in private deployments. See the [model catalog](MODEL_CATALOG.md) for current artifact and runtime details. The alias `finance_assistant` is a sample mapping, **not** a quality-based model recommendation.

Separation of concerns: Rails authenticates workspace users, resolves Tags, validates query plans, executes its own approved ActiveRecord filters and aggregates BigDecimal reports; this API never issues SQL to Rails. OCR is a separate service; unverified OCR amounts never enter authoritative reports.
