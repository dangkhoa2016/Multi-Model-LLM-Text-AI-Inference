# Benchmarks and performance evaluation — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](BENCHMARK.vi.md)


## GPU comparison notebook

The [GPU comparison notebook](../notebooks/gpu_api_comparison.ipynb) sends individual text jobs through `POST /v1/jobs/generations` to one configured private GPU gateway. Use the same tasks and generation settings when comparing answers. The CSV captures those settings and the reported metrics. Verify the actual model revision and hardware separately for each deployment.

Use client end-to-end time to compare the experience of using each deployment. It includes queueing, cold starts, HTTP and polling. Use engine-reported reading and writing rates when available; do not divide API output token counts by an unrelated engine interval. Observed VRAM is a sample. Quality and throughput under load need a separate evaluation.

The current template collects optional PostgreSQL job lifecycle and native engine telemetry. See the [API measurement contract](API_CONTRACT.md#optional-inference-telemetry) for units, scope and unsupported metrics. Earlier recorded comparisons used different measurement scopes; their CSVs remain unchanged.

The current notebook exports 43 columns. It omits unmeasured provider cold-start and peak GPU memory fields, while retaining observed memory samples and runtime startup timing. Coverage counts populated values among applicable fields of completed jobs (8 core and 17 extended fields). Known unsupported Strata decode steps and engine TTFT/TPOT are excluded where applicable; unexpected missing values still reduce coverage. Unsupported CSV values remain blank. A change in coverage scope is not a new measurement or a performance gain.

## Latest GPU benchmark — 36 jobs (21,700 tokens)

The 13 December 2026 live Kaggle comparison on NVIDIA L40S completed **36/36 jobs** (16 single-turn and 20 dialogue turns across four models), totaling **21,700 tokens** (5,405 input and 16,295 output) in 20 min 17 s. All jobs were fresh submissions, ended naturally and reported matching runtime identity. Applicable telemetry coverage was 270/270 core and 585/585 extended.

The user ran the GitHub notebook template on Kaggle in live BOTH mode, sequential dispatch, temperature 0, top_p 1.0, maximum 4096 output tokens. The elapsed interval was 10:49:34–11:09:51 ICT, including initial validation and preflight. Each model completed nine jobs; 32/36 jobs reported runtime reuse, with one initial load per model. No retry, recovered GET or cached result was used. The 36-row, 43-column export and notebook report agree on the measured results. The original executed artifacts are not distributed here; the historical CSVs below are separate experiments.

Arithmetic means across nine completed jobs per model, except token sums and initial startup (first job only). Native Strata and llama.cpp rates have different scopes; these are not aggregate token/time ratios. Sampled VRAM is not peak memory. Runtime startup is not provider cold start; persistent SSE HTTP time includes stream consumption and backpressure. The 43 blank CSV cells are expected: 16 single-turn turn fields and nine each for unsupported Strata decode steps, engine TTFT and TPOT.

| Model | Input tokens | Output tokens | E2E (s) | Worker (s) | Server total (s) | Queue (s) |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 1450 | 2956 | 50.24 | 21.08 | 46.66 | 23.65 |
| Ornith-1.5-35B-A3B | 1085 | 4732 | 15.76 | 8.96 | 10.64 | 1.64 |
| Nanbeige4.3-33B | 1466 | 3755 | 32.21 | 25.24 | 27.19 | 1.78 |
| Muse-Glimmer-30B | 1404 | 4852 | 35.85 | 27.29 | 30.62 | 3.16 |

| Model | Native reading (TPS) | Native writing (TPS) | Engine TTFT (ms) | Engine TPOT (ms/token) | Sampled VRAM (MiB) | Initial startup (s) | HTTP (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 330.32 | 87.06 | Unsupported | Unsupported | 45005 | 150.19 | 4.32 |
| Ornith-1.5-35B-A3B | 683.54 | 134.86 | 107.62 | 7.42 | 40463.22 | 7.40 | 3.99 |
| Nanbeige4.3-33B | 1298.92 | 20.30 | 122.83 | 49.25 | 36244.89 | 5.99 | 20.64 |
| Muse-Glimmer-30B | 341.07 | 23.29 | 175.53 | 42.96 | 29214.56 | 6.24 | 23.11 |

Qwen's mean queue time rose from 1.761 s in the preceding 13 December run (21,348 tokens, 16 min 16 s) to 23.645 s in this run. The cause is not established. This is a performance observation, not a generation failure. The experiment does not establish semantic quality, cost, an SLA or performance on other hardware. The notebook template was sourced from GitHub at commit `24d49a85195cd8a0039a8efc334735d341f51aca` (source at execution time, before documentation-only history integration). This is not a verified deployment commit for every worker.

[Measurement overview and native telemetry](data/fresh-measurement-overview.png) · [Single-turn charts](data/fresh-single-turn-dashboard.png) · [Multi-turn charts](data/fresh-multi-turn-dashboard.png) · [Programming example](data/single-turn-recorded-output.png) · [Dialogue example](data/continuous-talk-recorded-output.png).

All five images are Chromium captures of selected saved HTML from the 13 December 2026 executed notebook, with presentation styling and source captions. Request details were excluded; the programming image expands one answer and the dialogue example uses fictional facts. The screenshots are not captures of the Kaggle interface, and no inference was rerun. Earlier historical CSVs remain unchanged; the original historical images are not part of this release presentation.

## Historical GPU benchmark — 36 jobs (21,907 tokens)

A live Kaggle notebook compared four models on NVIDIA L40S: 16 independent jobs and 20 dialogue turns, sequential dispatch, temperature 0, top_p 1.0 and a maximum of 4096 output tokens. All 36 jobs completed with natural stop and matching reported runtime identity; all were new submissions. Total: 5,405 input + 16,502 output = 21,907 tokens.

| Model | Input tokens | Output tokens | Mean E2E (s) | Single-turn E2E (s) | Multi-turn E2E (s) | Mean worker (s) | Mean sampled GPU (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 1450 | 3036 | 34.34 | 58.75 | 14.82 | 21.15 | 45007.00 |
| Ornith-1.5-35B-A3B | 1085 | 4732 | 17.12 | 29.30 | 7.38 | 8.92 | 40464.22 |
| Nanbeige4.3-33B | 1466 | 3755 | 40.39 | 72.18 | 14.95 | 25.81 | 36240.89 |
| Muse-Glimmer-30B | 1404 | 4979 | 40.52 | 70.92 | 16.20 | 27.82 | 29217.56 |

[Historical measured CSV](data/gpu-comparison-fresh-36jobs.csv).

The historical CSV omits three identifier/timestamp fields and preserves all remaining values. E2E and worker time are not decode time; VRAM is sampled, not peak. Startup, HTTP and reuse cover 27/36 jobs; queue, cold-start, prefill, decode, decode TPS and peak VRAM are unavailable. No quality scores were assigned. The deployment SHA of this run is unverified; these are not GPU measurements of the current release revision.

## Production benchmark — 36-job recorded run

User-executed Kaggle live BOTH run, sequential; temperature 0, top_p 1.0, maximum 4096 output tokens. NVIDIA L40S; 16 single-turn + 20 continuous-talk jobs; 36/36 completed, natural stop, runtime identity matched; 36 new submissions, no retries or recovery. Batch duration 21 min 23 s (recorded). Total 5,370 input + 17,194 output = 22,564 tokens.

| Model | Input tokens | Output tokens | Mean E2E (s) | Single-turn E2E (s) | Multi-turn E2E (s) | Mean worker (s) | Mean sampled GPU (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 1415 | 3728 | 61.37 | 88.09 | 39.99 | 22.56 | 45005.00 |
| Ornith-1.5-35B-A3B | 1085 | 4732 | 15.15 | 23.98 | 8.09 | 8.97 | 40464.22 |
| Nanbeige4.3-33B | 1466 | 3755 | 30.89 | 60.66 | 7.08 | 25.50 | 36238.89 |
| Muse-Glimmer-30B | 1404 | 4979 | 34.27 | 62.17 | 11.95 | 27.89 | 29215.56 |

Limitations: E2E includes dispatch/polling and is not decode speed. Qwen mean multi-turn E2E was 39.986 s versus 1.306 s worker elapsed; the cause of the gap is not established. Startup, inference HTTP and runtime reuse cover 27/36 jobs; Nanbeige lacks these fields. Queue, cold-start, prefill, decode, decode TPS and peak VRAM are unavailable. Sampled VRAM is not peak. No TTFT/TPOT, general quality, SLA or cost claim. Manual scoring disabled; conversation history is resent by the client. The historical 16-job data is a separate run.

**Measurement provenance:** Results apply to the tested model revisions, quantization formats, inference backends and hardware configurations. The historical GPU records do not include the deployment commit SHA. These measurements are not a GPU test of the current release revision; release-specific automated tests are reported separately through CircleCI.

[Recorded metrics CSV](data/gpu-comparison-36jobs.csv). The CSV preserves the measured values while omitting identifiers and absolute run timestamps for privacy.

## Recorded four-model comparison

In a separate historical Kaggle comparison, the notebook submitted 16 independent single-turn jobs: programming, reasoning, arithmetic and logic across four L40S model profiles. The client dispatched jobs sequentially, model-first, with temperature 0, top_p 1 and max_output_tokens 4096. All 16 completed with natural stop and matching reported runtime identity. This run used an earlier deployment and notebook configuration.

[Recorded metrics CSV](data/gpu-comparison-historical-single-turn.csv) preserves the original Kaggle measurements, with identifiers and absolute run timestamps omitted for privacy. For this earlier run, the available records are the CSV and source-only notebook; executed outputs and rendered answers are not available. The current template is a later revision.

| Model | Jobs | Input tokens | Output tokens | Mean client E2E (s) | Median client E2E (s) | Mean observed VRAM (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 4 | 442 | 2761 | 62.96 | 28.34 | 45005.0 |
| Ornith-1.5-35B-A3B | 4 | 274 | 4285 | 35.20 | 21.40 | 40463.5 |
| Nanbeige4.3-33B | 4 | 401 | 3634 | 68.22 | 73.67 | 36237.0 |
| Muse-Glimmer-30B | 4 | 447 | 4141 | 73.31 | 73.28 | 29220.0 |

Total: 1,564 input + 14,821 output = 16,385 tokens. Client E2E, worker elapsed, tokens, sampled VRAM and reported runtime identity are available for all 16 jobs. Startup, inference HTTP and reuse fields are available for 12/16; the Nanbeige rows lack these fields. Queue, prefill, decode, decode tokens/s, server total, cold-start and peak VRAM fields are absent. Output lengths and cold starts differ, so the table compares the observed end-to-end experience, not model quality or decode throughput. No answer grading, cost, concurrent throughput or SLA was measured.

A separate production functional check on 11 December demonstrated successful GPU execution for all four models across five submissions. A 512-token smoke budget truncated Ornith and left Muse without visible content; a separate Muse arithmetic job at a 4096-token budget completed naturally with 780 output tokens. These checks are not part of the 16-job CSV and do not establish answer quality. A reasoning-heavy request may require more output tokens to return visible text.

## Persistent runtime and latency

In the historical single-turn comparison, Qwen, Ornith and Muse each reported one cold runtime and three reused runtimes. In the recorded 36-job comparison, each reported one initial runtime and eight reused runtimes. Nanbeige did not report reuse, startup or inference HTTP timing in the export; missing fields do not establish an absence of reuse. Use these fields to distinguish startup overhead from inference work. Repeated prompts can also benefit from caching, and the recorded data do not isolate decode throughput.

## Reproducing results

Start with the one-job example in section 1 of the [notebook template](../notebooks/gpu_api_comparison.ipynb). Confirm the planned count offline and use your own authenticated GPU gateway for live inference.

In exports, `batch_result_type` describes how results were collected. For new exports from the current template, check `batch_runtime_identity_check` before comparing profiles. In both the recorded CSV and new exports, check each row's reported `runtime_identity_check` and termination. A fresh file with missing runtime telemetry is marked `.runtime-unverified`.

## CPU mock benchmark endpoint

`POST /v1/jobs/benchmarks` allows an explicitly opted-in comparison among **at least two distinct resolved configured models**. Required: `request_id` (UUID), `models` array, `messages`, `opt_in=true`, positive `max_gpu_seconds` without an application cap. The current implementation is **CPU synthetic mock only**; `max_gpu_seconds` is a future policy input, not an active GPU reservation or measured consumption.

### Per-model settings

```json
{
  "request_id": "15f42dc0-2754-4ef1-86db-0f6f02d71999",
  "purpose": "comparison",
  "models": ["ornith_1_5_35b_a3b", "nanbeige4_3_33b"],
  "messages": [{"role": "user", "content": "Compare candidate responses."}],
  "model_config": {"temperature": 0.7, "max_output_tokens": 512},
  "model_configs": {"ornith_1_5_35b_a3b": {"max_output_tokens": 1024}},
  "opt_in": true,
  "max_gpu_seconds": 120
}
```

Each model's effective configuration appears in its run metadata. Values are **validated**, not executed by any model in mock mode. Unknown model IDs/options return 422; model catalog does not certify GPU compatibility. Replaying the same request with the same ID is idempotent; unknown outcomes are not automatic retry candidates.

When benchmarking your GPU deployment, report real input/output tokens, wall-clock timings, per-model cost basis, warm/cold status, VRAM samples and model/revision provenance with units and collection method. Do not fabricate unmeasured numbers, infer model quality from synthetic results, or call a gateway health check a benchmark.
