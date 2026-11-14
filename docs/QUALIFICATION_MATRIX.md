# Qualification matrix

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](QUALIFICATION_MATRIX.vi.md)

## Qualification by capability

| Capability | Evidence | Result |
|---|---|---|
| CPU FastAPI, authentication and strict schemas | Offline unit/integration tests | Checked |
| Shared PostgreSQL durable jobs, idempotency and fencing | Python 3.11/3.12 + PostgreSQL 15 in CI | Passed at recorded CI revision |
| Authenticated inference without application-imposed quotas | [Current usage policy](USAGE_POLICY.md) and admission regression tests | Checked |
| Safe CPU mock quickstart | README curl example and automated tests | Synthetic results only |
| GPU comparison notebook | Offline fixture tests; no live inference in CI | Preview, recovery and metrics checked |
| Optional Modal CPU mock worker | [CPU deployment receipt](CPU_DEPLOYMENT_RECEIPT.md) | One remote synthetic call completed |
| Private L40S GPU inference | Six configurations below | Real E2E passed (not quality/throughput) |
| Output quality, throughput under load and actual USD costs | Require separate evaluation | Not verified |
| Multi-gateway distributed HTTP guards and production SLA | Pre-auth controls are process-local | Not qualified |

## Private GPU E2E evidence through November 22, 2026

These are accepted **private deployments**, not public GPU endpoints or guarantees for new installations. Four primary models are followed by two optional Q8_0 variants. Ornith and Nanbeige **remain Q6_K by default**.

| Model / quantization | Result | Upstream weights revision | Details |
|---|---|---|---|
| Qwen3.8-Flash-Next / UD-IQ4_XS | GPU E2E PASS | `f5d175de2cf7f720d45d6064019a81fcf056e986` | [Model catalog](MODEL_CATALOG.md) |
| Ornith-1.5-35B-A3B / Q6_K | GPU E2E PASS (8 completed runs recorded) | `12393612fd4f730ff5aadc23e9b8f9648aa49ceb` | [Ornith historical receipt](GPU_ORNITH_P2.md) |
| Nanbeige4.3-33B / Q6_K | GPU E2E PASS | `27beacab2a230715a74d1817eb6c1c8e785c06a9` | [Nanbeige receipt](NANBEIGE_PREFLIGHT.md) |
| Muse-Glimmer-30B / Q8_0 | GPU E2E PASS | `f7904564af4d624372d459825c1eaf23af73677c` | [Muse Q8 evidence](MUSE_Q8_PREFLIGHT.md) |
| Ornith-1.5-35B-A3B / Q8_0 (optional) | GPU E2E PASS | `12393612fd4f730ff5aadc23e9b8f9648aa49ceb` | [Q8 candidates](Q8_CANDIDATES.md) |
| Nanbeige4.3-33B / Q8_0 (optional) | GPU E2E PASS | `27beacab2a230715a74d1817eb6c1c8e785c06a9` | [Q8 candidates](Q8_CANDIDATES.md) |

The revisions identify upstream model artifacts; they do not attest a different deployment's current weights. The repository contains validation summaries, not raw private logs. A completed non-mock request confirms that request used GPU; observed VRAM is not peak VRAM, and worker runtime is not end-to-end latency. See the [evidence index](EVIDENCE_INDEX.md), [model licenses](../models/LICENSES.md) and [inference usage policy](USAGE_POLICY.md).
