# Multi-Model LLM Text AI Inference

[![CI provider: CircleCI](https://img.shields.io/badge/CI-CircleCI-343434)](https://app.circleci.com/)
[![Source version](https://img.shields.io/badge/version-1.0.0-orange)](VERSION)
[![MIT License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![CPU mock default](https://img.shields.io/badge/inference-CPU%20mock-6A5ACD)
[![Docs EN/VI](https://img.shields.io/badge/docs-EN%20%7C%20VI-2ea44f)](docs/README.md)

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](README.vi.md)

A self-hosted gateway for text inference with an OpenAI-compatible Chat Completions API. Run a CPU mock locally or use a private Modal GPU gateway with persistent model runtimes and PostgreSQL-backed jobs.

[Run the CPU mock](#quickstart-with-curl) · [Benchmark validation](#benchmark--validation-notebook) · [Deploy a private GPU gateway](docs/DEPLOYMENT.md#gpu-boundary)

## At a glance

- **Unified API:** OpenAI-compatible text Chat Completions and asynchronous jobs; select a model per request.
- **Durable jobs:** PostgreSQL, idempotency, claim fencing and GET-only recovery after uncertain outcomes; client-scoped access.
- **Four GPU runtimes:** Qwen UD-IQ4_XS (Strata); Ornith, Nanbeige and Muse Q8_0 (llama.cpp), with container-local engine reuse.
- **Safe default:** local CPU mock with SQLite; no GPU or cloud account required. Private GPU inference is explicit opt-in.
- **Validation:** measured benchmark evidence and an independent reproduction workflow. See [validation scope](docs/VALIDATION.md) and [usage policy](docs/USAGE_POLICY.md).

## GPU evaluation

The 13 December 2026 live Kaggle comparison on NVIDIA L40S completed **36/36 jobs** (16 single-turn and 20 dialogue turns across four models), totaling **21,700 tokens** (5,405 input and 16,295 output) in 20 min 17 s. All jobs were fresh submissions, ended naturally and reported matching runtime identity. Applicable telemetry coverage was 270/270 core and 585/585 extended.

[Historical measured CSV](docs/data/gpu-comparison-fresh-36jobs.csv) · [Latest results and methodology](docs/BENCHMARK.md)

![Measurement overview](docs/data/fresh-measurement-overview.png)

![Single-turn comparison](docs/data/fresh-single-turn-dashboard.png)

![Multi-turn comparison](docs/data/fresh-multi-turn-dashboard.png)

The images above show the 13 December 2026 live benchmark (21,700 tokens). They are Chromium captures of selected stored notebook HTML with presentation styling, not Kaggle UI screenshots; no inference was rerun. The linked historical CSV is from the separate 21,907-token run. Measurements describe the tested configuration, not answer quality or GPU qualification of the current revision. See the [measurement contract](docs/API_CONTRACT.md#optional-inference-telemetry).

Deployment resource names and non-secret runtime settings can be overridden without editing source. See the [deployment configuration](docs/DEPLOYMENT.md#deployment-configuration-and-portability); L40S is the benchmark reference, not a guarantee for other GPUs.

## Architecture

```mermaid
flowchart LR
    C["Clients / Notebooks"] --> G["FastAPI Gateway"]
    G --> M["CPU mock"]
    M --> S[("SQLite")]
    G --> W["4 Modal GPU workers"]
    G <--> P[("PostgreSQL")]
    W <--> P
    G <--> R[("Redis")]
```

Model workers run independently; PostgreSQL persists jobs and results, while Redis protects the gateway. See [architecture](docs/ARCHITECTURE.md).

## Quickstart with curl

If access is restricted, sign in to GitHub before cloning the tag or downloading the notebook.

```bash
git clone --branch v1.0.0 https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference.git
cd Multi-Model-LLM-Text-AI-Inference
```

Run the example with Bash, Python 3.11+ and curl 7.76+. It runs on a local machine without a GPU or cloud account.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
(
  set -eu
  API_BASE='http://127.0.0.1:8000'
  if curl -s --max-time 1 -o /dev/null "$API_BASE/health"; then
    echo 'Port 8000 is already in use.' >&2
    exit 1
  fi
  workdir="$(mktemp -d)"
  export LLM_TEXT_MODE=mock
  export LLM_TEXT_DATABASE_URL="sqlite:///$workdir/chat.sqlite3"
  export LLM_TEXT_API_BEARER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  llm-text-gateway &
  gateway_pid=$!
  trap 'kill "$gateway_pid" 2>/dev/null || true; wait "$gateway_pid" 2>/dev/null || true; rm -rf -- "$workdir"' EXIT
  for attempt in $(seq 1 30); do
    if curl -fsS --max-time 1 "$API_BASE/health" >/dev/null 2>&1; then break; fi
    kill -0 "$gateway_pid"
    sleep 1
  done
  curl -fsS "$API_BASE/health" >/dev/null
  CHAT_IDEMPOTENCY_KEY="$(python -c 'import uuid; print(uuid.uuid4())')"
  curl --fail-with-body -sS --max-time 15 "$API_BASE/v1/chat/completions" \
    -H "Authorization: Bearer $LLM_TEXT_API_BEARER_TOKEN" \
    -H 'Content-Type: application/json' \
    -H "Idempotency-Key: $CHAT_IDEMPOTENCY_KEY" \
    --data '{"model":"ornith_1_5_35b_a3b","messages":[{"role":"user","content":"Hello"}],"stream":false}'
  printf '\n'
)
```

Expect HTTP 200 and a synthetic CPU mock response. The example uses a temporary token and cleans up the database and gateway process on exit. See the [job submission and GET recovery recipe](docs/CLIENT_INTEGRATION.md#quickstart-with-curl) for persistent jobs.

## Benchmark & Validation Notebook

The notebook is an independent test and measurement client, not a gateway runtime component or an API integration requirement.

1. Open [gpu_api_comparison.ipynb](notebooks/gpu_api_comparison.ipynb) in GitHub and download the raw file if access is restricted. Open it in Jupyter or upload it to Colab or Kaggle.
2. Choose **Run All** with the defaults. Expect `Planned jobs: 16` (four tasks × four models). Preview makes no HTTP requests, generates no answers and writes no CSV.
3. For the first live check, follow the **one-job example** in notebook section 1. Select a model enabled on your private `modal` gateway. Live inference can incur GPU charges.

Set `DISPLAY_LANGUAGE` to `en` or `vi` for notebook messages. Sections 3–7 cover credentials, timeouts, CSV and recovery. For GET-only recovery, use `RUN_MODE = "lookup"` with `SAVED_REQUEST_ID` and `SAVED_MODEL_ID`. Keep `COMPARISON_RUN_ID` stable while recovering the same experiment.

See the [recorded four-model GPU comparison](docs/BENCHMARK.md) for measured results and scope. The default preview does not generate new results.

## Model catalog

| ID | Upstream weights | Quantization | Runtime |
|---|---|---|---|
| `qwen3p8_flash_next` | [Unsloth Qwen3.8-Flash-Next GGUF](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF) | `UD-IQ4_XS` | Strata |
| `ornith_1_5_35b_a3b` | [Ornith-1.5-35B-A3B GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q8_0` | llama.cpp |
| `nanbeige4_3_33b` | [Nanbeige4.3-33B GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q8_0` | llama.cpp |
| `muse_glimmer_30b` | [Muse-Glimmer-30B GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF) | `Q8_0` | llama.cpp |

## Private GPU deployment

Enable only the models you intend to run. The four pinned weight sets together require about **196.28 GB** of disk space before runtime, cache and temporary files. Follow the [deployment guide](docs/DEPLOYMENT.md#gpu-boundary) for Modal, shared PostgreSQL and gateway Redis.

The default CPU mock advertises three model IDs. In `modal` mode, public `GET /v1/models` reflects `LLM_TEXT_ENABLED_MODELS`. Model detail requires a Bearer token and reports the configured profile. See the [validation guide](docs/VALIDATION.md) for the scope of private L40S checks.

## API and operations

- All four GPU models support `purpose=general_chat` with `response_format.type=text`. Nanbeige Q8 additionally supports the registered `finance_query_plan_v1` JSON-schema and provisional SSE. The other three GPU profiles send buffered SSE. [API contract](docs/API_CONTRACT.md)
- `POST /v1/jobs/benchmarks` and its `model_configs` overrides run on the CPU mock. GPU mode returns HTTP 422. The notebook submits individual generation jobs for GPU comparison. [Benchmark methodology](docs/BENCHMARK.md)
- In the optional finance integration, Rails enforces workspace access, resolves Tags and `effective_confirmed`, runs ActiveRecord filters and computes amounts with BigDecimal. The gateway proposes query plans. [Finance query plans](docs/FINANCE_QUERY_PLANS.md)
- Hosted gateways share Redis rate limits for public requests and peer lockout. The configured database persists inference results and metrics. Model output can echo submitted text. [Security](docs/SECURITY.md) · [Operations](docs/OPERATIONS.md)

## Documentation

[Documentation guide](docs/README.md) · [Architecture](docs/ARCHITECTURE.md) · [Client integration](docs/CLIENT_INTEGRATION.md) · [Validation evidence](docs/VALIDATION.md) · [Release notes](RELEASE_NOTES.md)

CircleCI runs automatic validation. The CI badge identifies the provider. The version badge is static and checked against `VERSION` and `pyproject.toml`. See the [validation guide](docs/VALIDATION.md) for validation tied to a source revision.

The source is MIT-licensed. Model weights and runtimes have [separate terms](MODEL_LICENSE.md).
