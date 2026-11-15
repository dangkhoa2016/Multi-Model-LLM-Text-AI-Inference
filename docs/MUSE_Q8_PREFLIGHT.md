# Muse-Glimmer-30B Q8_0 — private GPU preflight

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](MUSE_Q8_PREFLIGHT.vi.md)

Status: **private L40S GPU E2E PASS (2026-11-22 UTC)** for one bounded text-only smoke. Quality, load throughput and USD billing are not yet qualified.

This model uses a GGUF file from `ggml-org/Muse-Glimmer-30B-GGUF`, not the Meta `Q4_K_M` text build. The model stays opt-in in the default catalog; it can run only in an explicitly configured private `modal-gpu-muse` gateway.

| Field | Pinned value |
| --- | --- |
| Model ID | `muse_glimmer_30b` |
| Quantization | `Q8_0` |
| Repository | `ggml-org/Muse-Glimmer-30B-GGUF` |
| Revision | `f7904564af4d624372d459825c1eaf23af73677c` |
| File | `Muse-Glimmer-30B-Q8_0.gguf` |
| Bytes | `29612961088` |
| SHA-256 | `2c280b3334b8d980412cf26e1ef62b65cea293e99cce1a8d8b934aa17c2c0bce` |
| License | `apache-2.0` |
| GPU target | Single L40S 48 GB; observed 27,522 MiB sampled (not peak) |
| Runtime | llama.cpp CUDA image pinned by digest in `modal_gpu_muse_p2.py` |

## Recorded private GPU E2E — 2026-11-22 UTC

- PostgreSQL job: `31ce2c6c-41a1-45a7-879c-c7acf6eb51d1`, both job and run `completed`, `mock=false`.
- Response `READY`, input 62 tokens, output 92 tokens; worker elapsed 12.626 seconds.
- Observed GPU memory: 27,522 MiB (not a peak measurement). The Q8 file was verified by its full SHA-256 on the Modal Volume.
- Source/runtime: `ggml-org` Q8_0 revision pinned above; llama.cpp CUDA build 12282.
- The initial Muse attempt exposed a three-mode-only global quota admission guard. This was the older admission implementation; the published source no longer imposes authenticated GPU reservation/job quotas. CPU regressions cover current admission and fencing. No duplicate GPU request was sent.

## Reproduction checklist

1. Verify llama-server binary version and Muse architecture support in the pinned CUDA image (**b10353 or newer**).
2. Reuse the existing approved private weights Volume for Muse Q8_0; do not create another PostgreSQL database.
3. Download only the exact file/revision listed above to the private Volume and verify actual byte length and SHA-256 before use. Keep it out of Git.
4. Mount the existing `llm_text_staging` PostgreSQL via `LLM_TEXT_DATABASE_URL`; don't create a new database. Validate the existing Alembic schema; there is no authenticated application quota.
5. Deploy the private, non-HTTP Muse worker and enable a single-model GPU gateway mode explicitly. No retries on uncertain execution.
6. Submit one small text-only request and accept only if PostgreSQL records `completed`, `mock=false`, a nonempty answer, tokens, elapsed time and observed VRAM.
7. Step 6 is recorded as completed above for the accepted private deployment; do not extrapolate that result to quality, throughput or another deployment.

The default catalog still treats the model as optional (`optional=True`). The profile's `metadata_only` field is a metadata-schema sentinel; the separate E2E record below proves only this private deployment, not other instances.

Links: [Model file](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF/blob/main/Muse-Glimmer-30B-Q8_0.gguf) · [Meta llama.cpp build requirement](https://huggingface.co/meta-models/Muse-Glimmer-30B-GGUF).
