# Model catalog — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](MODEL_CATALOG.vi.md)


| Logical model ID | Weight source | Quantization | Runtime | Validation scope |
|---|---|---|---|---|
| `qwen3p8_flash_next` | `unsloth/Qwen3.8-Flash-Next-GGUF` | `UD-IQ4_XS` | Strata v3.1 selector `UD-IQ4_XS-v31`; L40S, host RAM 96 GiB | L40S text generation verified |
| `ornith_1_5_35b_a3b` | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `Q8_0` | llama.cpp; L40S | L40S text generation verified |
| `nanbeige4_3_33b` | `CVLTAI/Nanbeige4.3-33B-GGUF` | `Q8_0` | llama.cpp; L40S | L40S text generation verified |
| `muse_glimmer_30b` | [ggml-org/Muse-Glimmer-30B-GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF) | `Q8_0` | llama.cpp; L40S | L40S text generation verified |

The modal catalog uses four canonical IDs; the default mock catalog has three. Static metadata `gpu_ready=false` is not a readiness probe. Aliases finance_assistant, query_planner and report_analyst are examples, not quality rankings. See Q8 configuration, [validation guide](VALIDATION.md) and [benchmark](BENCHMARK.md) for revision and measurement scope.

## Pinned weights and runtime

Qwen uses four GGUF shards (93,672,359,738 bytes total), selector `UD-IQ4_XS-v31` and Strata image `ghcr.io/niko1221/strata@sha256:395a27a39c59bd3310a2caf659f83f550947be826c18f2d031b1606bbad3d489`. Shard SHA-256 verification was performed at acquisition; the worker checks the saved manifest and file sizes. See [Modal configuration](../modal_gpu_qwen.py) and [manifest/runtime contract](../src/multi_model_llm_text_ai_inference/engines/strata_qwen.py). No weights are bundled.

Worker path: `/weights/f5d175de2cf7f720d45d6064019a81fcf056e986/UD-IQ4_XS/`.

| GGUF shard | Size (bytes) |
|---|---:|
| `Qwen3.8-Flash-Next-UD-IQ4_XS-00001-of-00004.gguf` | 10,946,618 |
| `Qwen3.8-Flash-Next-UD-IQ4_XS-00002-of-00004.gguf` | 49,604,491,008 |
| `Qwen3.8-Flash-Next-UD-IQ4_XS-00003-of-00004.gguf` | 15,256,783,680 |
| `Qwen3.8-Flash-Next-UD-IQ4_XS-00004-of-00004.gguf` | 28,800,138,432 |

See the [benchmark methodology](BENCHMARK.md) for measurement scope. Runtime qualification does not establish general answer quality, throughput under load or cost.

## Q8_0 weights: Ornith and Nanbeige

| Profile | Ornith | Nanbeige |
| --- | --- | --- |
| Model ID | `ornith_1_5_35b_a3b` | `nanbeige4_3_33b` |
| Private mode | `modal-gpu-ornith-q8` | `modal-gpu-nanbeige-q8` |
| Source repo | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `CVLTAI/Nanbeige4.3-33B-GGUF` |
| Revision | `12393612fd4f730ff5aadc23e9b8f9648aa49ceb` | `27beacab2a230715a74d1817eb6c1c8e785c06a9` |
| File | `Ornith-1.5-35B-Q8_0.gguf` | `Nanbeige4.3-33B-q8_0.gguf` |
| Size, bytes | `37802149280` | `35195128544` |
| SHA-256 | `de46c4baf4b4dd85ea438bb0f757f21c38841a353506579979bba114311658c3` | `1f1961698180c0ff68d89d1ba057204538af5f6f4a0ac937c4ea5ec77a4f8472` |
| License | MIT | Apache-2.0 |
| Isolated Q8 directory | `/weights/ornith-q8` | `/weights/nanbeige-q8` |


## Q8_0 weights: Muse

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
| GPU target | Single L40S 48 GB |
| Runtime | llama.cpp CUDA image pinned by digest in `modal_gpu_muse.py` |

Muse requires llama-server b10353 or newer with Muse architecture support; use the pinned CUDA image in `modal_gpu_muse.py`.

## Nanbeige CPU preflight

Read-only checks for the canonical Q8_0 profile; no GPU inference or weight downloads.

### Usage from a cloned worktree

Offline, read-only profile check:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py
```

Optional online checks (only model metadata + small tokenizer JSON; no weights):

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --online-metadata --online-template
```

Display a **non-executed** localhost-only command with an operator-selected future path:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --weights-path /weights/nanbeige-q8/Nanbeige4.3-33B-q8_0.gguf \
  --preview-command --ctx-size 2048 --gpu-layers 99
```

Only after separately acquiring the full artifact, check complete bytes explicitly:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --weights-path /weights/nanbeige-q8/Nanbeige4.3-33B-q8_0.gguf \
  --verify-weights
```

The `--verify-weights` operation reads and hashes an existing local file; it does **not** download it. The `--preview-command` operation never runs the command and does not need a downloaded artifact.
