# Nanbeige Q6_K — CPU preflight and deployment record

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](NANBEIGE_PREFLIGHT.vi.md)

## Scope

This page covers the CPU preflight tool and the Nanbeige deployment milestones. The tool checks metadata, the chat template and existing artifacts. See the [qualification matrix](QUALIFICATION_MATRIX.md) for per-model P2 results.

## Upstream metadata and GGUF checksum

| Field | Candidate value |
| --- | --- |
| Model ID | `nanbeige4_3_33b` |
| Quantization | `Q6_K` |
| GGUF repo | `CVLTAI/Nanbeige4.3-33B-GGUF` |
| GGUF revision | `27beacab2a230715a74d1817eb6c1c8e785c06a9` |
| Filename | `Nanbeige4.3-33B-q6_k.gguf` |
| Upstream-reported size | `27174308576` bytes |
| Upstream-reported LFS SHA-256 | `4b363aad9a6c5040ca3f53d6eb41123534759c8226c2c6a4fb7bcc92cbfe8768` |
| Upstream-declared license | Apache-2.0; verify the exact revision and base-model terms |
| Tokenizer source | `Nanbeige/Nanbeige4.3-33B` |
| Tokenizer revision | `df919e1e2cf077a22204c78b6c826bf3db18bc08` |
| Validation | CPU preflight, full GGUF checksum, L40S smoke and one P2 E2E run recorded |

References: https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF and https://huggingface.co/Nanbeige/Nanbeige4.3-33B

## Usage from a cloned worktree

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
  --weights-path /weights/nanbeige/Nanbeige4.3-33B-q6_k.gguf \
  --preview-command --ctx-size 2048 --gpu-layers 99
```

Only after separately acquiring the full artifact, check complete bytes explicitly:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --weights-path /weights/nanbeige/Nanbeige4.3-33B-q6_k.gguf \
  --verify-weights
```

The `--verify-weights` operation reads and hashes an existing local file; it does **not** download it. The `--preview-command` operation never runs the command and does not need a downloaded artifact.

## Historical milestone · direct L40S smoke

On November 21, 2026, full-file SHA-256 verification of the Q6_K checkpoint passed in Colab and on the Modal Volume. A direct L40S smoke reported READY with 45 input tokens, 2 output tokens, 25,941 MiB observed VRAM and 18.626 seconds, using `--jinja` and `enable_thinking=false`. The temporary smoke app stopped with zero running tasks. This milestone checked weight loading and direct text generation.

## P2 milestone · gateway and PostgreSQL E2E

The deployment validation summary through November 21, 2026 records **one completed Nanbeige run** through the FastAPI gateway, the private L40S worker and shared PostgreSQL (Alembic `20261117_0002`). See the [qualification matrix](QUALIFICATION_MATRIX.md) for evidence and [deployment](DEPLOYMENT.md) for supported setup.

- The `modal-gpu-nanbeige` mode requires `LLM_TEXT_GPU_NANBEIGE_ENABLED=1`. The gateway defaults to `mock`.
- The worker uses Modal app `multi-model-llm-text-nanbeige-q6k-p2`, Volume `multi-model-llm-text-nanbeige-q6k-p2-weights` and Secret `multi-model-llm-text-nanbeige-postgresql`. The worker Secret needs only `LLM_TEXT_DATABASE_URL` pointing to the same existing PostgreSQL database used by the gateway and other GPU workers. The legacy daily GPU reservation admission is no longer enforced by the updated gateway.
- The text-generation gateway no longer imposes a 160-token, 2,000-character or single-container ceiling on `nanbeige4_3_33b`. The private worker still uses `retries=0` to prevent ambiguous GPU replays. Redeployment is required for these source changes to affect Modal. Quality benchmarks and support for `enable_thinking=true` require separate evaluation.
