# Model catalog — English

[Tiếng Việt](MODEL_CATALOG.vi.md)

| Logical model ID | Candidate weights / source | First trial quant | Runtime target | Current state |
|---|---|---|---|---|
| `qwen3p8_flash_next` | Qwen3.8-Flash-Next via [Strata models guide](https://github.com/Niko1221/Strata/blob/main/docs/MODELS.md) | `UD-IQ4_XS` | Strata; L40S + hard 96 GiB RAM trial | configured only |
| `ornith_1_5_35b_a3b` | [ornith-ai/Ornith-1.5-35B-A3B-GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q6_K` | llama.cpp candidate; L40S | configured only |
| `nanbeige4_3_33b` | [CVLTAI/Nanbeige4.3-33B-GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q6_K` | llama.cpp candidate; L40S | configured only |
| `muse_glimmer_30b` | [meta-models/Muse-Glimmer-30B-GGUF](https://huggingface.co/meta-models/Muse-Glimmer-30B-GGUF) | `Q4_K_M` | optional, disabled | not served |

No model revision, specific GGUF file digest, runtime engine digest, license acceptance, throughput, quality, cost or GPU compatibility is claimed verified here. No weights are included. Before enabling any worker, select and pin model artifact SHA, license, exact runtime/engine image, tokenizer and chat template, then run independent acceptance. The alias table currently maps `finance_assistant`/`query_planner` to Ornith and `report_analyst` to Nanbeige solely as a **development example**, not a recommendation based on quality evidence.
