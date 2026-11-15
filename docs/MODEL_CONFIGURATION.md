# Model configuration — English

[Tiếng Việt](MODEL_CONFIGURATION.vi.md)

The CPU catalog advertises only gateway-enforced options: `temperature` 0..2 (default 0), `top_p` greater than 0..1 (default 1), `max_output_tokens` 1..2048 (default 512), `stop` 0..4 strings (each max 100 characters). `model_config_schema` is available from the authenticated detail route. Unknown keys fail HTTP 422. These options have not been tested against actual GPU engines; **the mock does not apply any generation option**. No native JSON-constrained decoding, tool calling, reasoner controls or long-context fidelity is claimed.

Model alias resolution occurs at acceptance, not at GET time. Each job stores the immutable resolved model ID. Persist revision/quant/runtime engine digest in a future pinned manifest before any GPU deployment. Changing an alias must be an audited operation and must not rewrite already accepted jobs. Fallback is disabled in the foundation.

## Per-model benchmark overrides (CPU contract)

`POST /v1/jobs/benchmarks` accepts both shared `model_config` defaults and optional `model_configs` keyed by **selected** model IDs. For example, `"model_config": {"temperature": 0.7}` plus `"model_configs": {"ornith_1_5_35b_a3b": {"max_output_tokens": 1024}}` preserves `temperature=0.7` for both models while changing only that model's token ceiling. Unknown model keys and unknown option names are rejected with HTTP 422. The resolved effective configuration is stored as metadata per run, not raw prompt text. In CPU mock mode these options are validated and recorded but **not used by a live model engine**. Runtime-specific capabilities must be independently verified before enabling GPU.
