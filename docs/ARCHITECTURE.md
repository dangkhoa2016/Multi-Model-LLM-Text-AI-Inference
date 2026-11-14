# Architecture — English

[Tiếng Việt](ARCHITECTURE.vi.md)

The current deliverable provides **phase A and a CPU-only security/durable-job foundation from phase B**. Clients call FastAPI through public metadata GETs or authenticated async jobs. API model aliases map to fixed model IDs; no aliases are dynamically changed. SQLAlchemy stores job metadata, SHA-256 input/config digests, owner identity and synthetic result data in SQLite (offline) or PostgreSQL (after operator migration). **The raw prompt is never persisted.** CPU mock returns an explicitly synthetic message.

Future design from the implementation plan: one Modal App, one CPU gateway, PostgreSQL job ledger, separate on-demand GPU workers per model, separate volumes, and no direct Rails finance DB access. No production worker scheduler, lease heartbeat, GPU implementation or runtime model revision is present in this foundation. Do not infer GPU readiness from `/health`.

Registry has three configured main models (Qwen3.8-Flash-Next, Ornith-1.5-35B-A3B, Nanbeige4.3-33B) and optional, disabled Muse-Glimmer-30B. Qwen Strata and llama.cpp adapters are **fail-closed stubs**. Future validation of model licenses, checksums, engine support and exact weights is mandatory. The alias `finance_assistant` is a sample mapping, **not** a quality-based model recommendation.

Separation of concerns: Rails authenticates workspace users, resolves Tags, validates query plans, executes its own approved ActiveRecord filters and aggregates BigDecimal reports; this API never issues SQL to Rails. OCR is a separate service; unverified OCR amounts never enter authoritative reports.
