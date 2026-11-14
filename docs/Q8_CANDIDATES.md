# Ornith and Nanbeige Q8_0 — private candidate acceptance

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](Q8_CANDIDATES.vi.md)

**GPU E2E acceptance (2026-11-22):** Both Q8 artifacts were verified by full SHA-256 in the existing private Modal Volumes. Both dedicated Q8 workers completed real L40S inference through the private FastAPI → PostgreSQL → Modal path, with nonempty output and `mock=false`. The accepted Q6_K workers and artifacts remain unchanged.

The Q8 candidates have independent optional model IDs and GPU modes. The default model selection remains on the original Q6_K versions pending an **explicit** promotion decision; passing E2E does not automatically change defaults.

| Candidate | Ornith | Nanbeige |
| --- | --- | --- |
| Model ID | `ornith_1_5_35b_a3b_q8` | `nanbeige4_3_33b_q8` |
| Private mode | `modal-gpu-ornith-q8` | `modal-gpu-nanbeige-q8` |
| Source repo | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `CVLTAI/Nanbeige4.3-33B-GGUF` |
| Revision | `12393612fd4f730ff5aadc23e9b8f9648aa49ceb` | `27beacab2a230715a74d1817eb6c1c8e785c06a9` |
| File | `Ornith-1.5-35B-Q8_0.gguf` | `Nanbeige4.3-33B-q8_0.gguf` |
| Size, bytes | `37802149280` | `35195128544` |
| SHA-256 | `de46c4baf4b4dd85ea438bb0f757f21c38841a353506579979bba114311658c3` | `1f1961698180c0ff68d89d1ba057204538af5f6f4a0ac937c4ea5ec77a4f8472` |
| License | MIT | Apache-2.0 |
| Dedicated app | `multi-model-llm-text-ornith-q8-p2` | `multi-model-llm-text-nanbeige-q8-p2` |
| Existing Volume | `multi-model-llm-text-ornith-q6k-p1-weights` | `multi-model-llm-text-nanbeige-q6k-p2-weights` |
| Isolated Q8 directory | `/weights/ornith-q8` | `/weights/nanbeige-q8` |
| GPU E2E | **PASS** | **PASS** |

## Preflight evidence

- The old Q6_K artifacts are still present at their original paths with their original byte counts (Ornith: 29,208,731,392 bytes; Nanbeige: 27,174,308,576 bytes).
- Both Q8 artifacts were downloaded and verified on Modal CPU, matching the exact size and full SHA-256 listed above.
- Both existing environments and existing PostgreSQL Secrets were reused; no new database, Volume, or Environment was created. Both DB identity checks matched the approved shared `llm_text_staging` database.
- CPU suite after the gateway SDK dependency fix and Nanbeige auto-fit: **370 passed, 10 skipped** (live PostgreSQL CI tests require their dedicated test database). Ruff lint and `git diff --check`: **PASS**. Additional CPU-only runtime contract tests validate localhost llama-server command construction, Jinja options, response metrics, cross-model rejection and fail-closed artifact checks without starting a GPU.
- Both Q8 workers were redeployed in their existing environments, without a public HTTP route, with `min_containers=0`, `retries=0` and fenced execution. The deployed autoscaler reports `max_containers=null` and no override for both workers; the former artificial `max_containers=1` cap was removed.

## Historical GPU quota / admission (old deployed source)

A single private Nanbeige Q8 E2E submission on 2026-11-22 returned HTTP `429`, `Quota exceeded: jobs_per_day`. It did **not** create a job ID or dispatch the GPU. A subsequent PostgreSQL read-only audit confirmed **4/5** global GPU reservations, **5/5** `owner` jobs per day, **5/5** `owner` model runs per day, and no active or uncertain runs. At that historical audit point, both Q8 model IDs had **zero** admitted runs; subsequent acceptance runs are documented below. Do not change identities, clear counters or bypass quota to force an acceptance result.

These were **historical 2026-11-22 quota observations**, not a requirement to wait in the updated source. Current code no longer rejects jobs based on daily quotas. See [Inference usage policy](USAGE_POLICY.md). The existing CPU gateway and both Q8 workers were redeployed on 2026-11-22 with the updated source. The CPU gateway image now installs the full Modal SDK and dependencies required for private dispatch.

## GPU E2E acceptance evidence (2026-11-22)

Both models completed one real private FastAPI → shared PostgreSQL `llm_text_staging` → Modal L40S inference, with `completed`, `mock=false`, nonempty response text, and no error code.

| Metric | Ornith Q8_0 | Nanbeige Q8_0 |
| --- | ---: | ---: |
| GPU E2E | **PASS** | **PASS** |
| Job ID | `bd55f422-564b-4221-8d2f-83d5cc17763e` | `3483600d-f4e4-4749-9eac-9b436819a202` |
| Run ID | `787908cc-d963-4c18-bc71-57c98a7571b0` | `aaa2a198-dc3f-43ac-8be9-7acc096fad92` |
| Input / output tokens | 15 / 34 | 45 / 2 |
| Worker elapsed (seconds) | 10.692 | 38.428 |
| Observed VRAM (MiB) | 40,460 | 43,606 |

The initial Ornith request `8553e555-3e22-4f8f-b4d3-7d5bd303b744` remained `queued` (`CPU_DISPATCH_NOT_CLAIMED`): the CPU gateway image lacked the Modal SDK dependency `grpclib`. After installing `modal==1.6.4` in that image and redeploying the existing gateway, a distinct Ornith request completed successfully.

The first Nanbeige Q8 run (`4a728e39-83ad-4e75-94ca-83fe777b1e44`) remained `execution_uncertain` with `GPU_STAGE_SERVER_READY`. An independent no-prompt GPU startup diagnostic classified CUDA/context-memory allocation failure with fixed GPU layers; starting llama-server using `--n-gpu-layers auto --fit on` returned a healthy server without imposing a fixed context cap. After updating only the Nanbeige Q8 adapter and redeploying its existing worker, a **new** Nanbeige request completed successfully. Neither old run was replayed, erased or reclassified.

The worker elapsed time excludes gateway dispatch, startup provisioning and other end-to-end latency. Observed VRAM is not peak VRAM. These are single-request deployment acceptance checks, **not** a model-quality or throughput benchmark. Both Q8 models remain optional; the accepted Q6_K model IDs, weights and default selection remain unchanged. GitHub Release v1.0.0 has been published. Promotion of either optional Q8_0 variant to the default remains a separate, explicit user decision.
