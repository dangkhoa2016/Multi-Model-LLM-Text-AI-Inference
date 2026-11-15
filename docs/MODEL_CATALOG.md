# Model catalog — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](MODEL_CATALOG.vi.md)


| Logical model ID | Candidate weights / source | First trial quant | Runtime target | Current state |
|---|---|---|---|---|
| `qwen3p8_flash_next` | `unsloth/Qwen3.8-Flash-Next-GGUF` | `UD-IQ4_XS` | Strata v3.1 selector `UD-IQ4_XS-v31`; L40S, host RAM 96 GiB | private GPU E2E PASS |
| `ornith_1_5_35b_a3b` | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `Q6_K` | llama.cpp; L40S | private GPU E2E PASS |
| `nanbeige4_3_33b` | `CVLTAI/Nanbeige4.3-33B-GGUF` | `Q6_K` | llama.cpp; L40S | private GPU E2E PASS |
| `muse_glimmer_30b` | [ggml-org/Muse-Glimmer-30B-GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF) | `Q8_0` | llama.cpp; L40S | private GPU E2E PASS; default catalog opt-in |
| `ornith_1_5_35b_a3b_q8` | [Ornith GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q8_0` | llama.cpp; L40S | optional E2E PASS, Q6_K unchanged |
| `nanbeige4_3_33b_q8` | [Nanbeige GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q8_0` | llama.cpp; L40S | optional E2E PASS, Q6_K unchanged |

Private deployment evidence (through November 22, 2026): all four primary model backends passed real L40S E2E, as did optional Ornith and Nanbeige Q8_0 variants. Earlier PostgreSQL counts included 8 Ornith Q6_K runs and one each for Nanbeige Q6_K and Qwen. All use the existing shared PostgreSQL database; see the [qualification matrix](QUALIFICATION_MATRIX.md) and [Q8 evidence](Q8_CANDIDATES.md). Qwen source revision `f5d175de2cf7f720d45d6064019a81fcf056e986`, four GGUF shards (93,672,359,738 bytes total) and Strata image digest are pinned in the GPU implementation; SHA-256 shard verification was performed at acquisition, while the live worker checks the saved manifest and sizes. No weights are bundled. These checks do **not** certify quality, throughput at load, financial output correctness, model license clearance, real USD costs or production readiness. Public `/v1/models` metadata `gpu_ready=false` is a static catalog flag, **not** an online readiness probe or a denial of private deployment evidence. Aliases `finance_assistant`/`query_planner` (Ornith) and `report_analyst` (Nanbeige) are developer examples, not quality rankings.
