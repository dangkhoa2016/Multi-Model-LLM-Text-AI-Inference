# Benchmark contract — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](BENCHMARK.vi.md)


`POST /v1/jobs/benchmarks` allows an explicitly opted-in comparison among **at least two distinct resolved configured models**. Required: `request_id` (UUID), `models` array, `messages`, `opt_in=true`, positive `max_gpu_seconds` without an application cap. The current implementation is **CPU synthetic mock only**; `max_gpu_seconds` is a future policy input, not an active GPU reservation or measured consumption.

## Per-model settings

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

When a separately approved GPU runtime exists, report real input/output tokens, wall-clock timings, per-model cost basis, warm/cold status, VRAM samples and model/revision provenance with units and collection method. Do not fabricate unmeasured numbers, infer model quality from synthetic results, or call a gateway health check a benchmark.
