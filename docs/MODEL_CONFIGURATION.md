# Model configuration — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](MODEL_CONFIGURATION.vi.md)


The CPU catalog advertises only gateway-supported options: `temperature` 0..2 (default 0), `top_p` greater than 0..1 (default 1), positive `max_output_tokens` without an application maximum (default 512), and optional `stop` strings without an application count/length cap. Model context is runtime-derived rather than a hard-coded gateway ceiling. `model_config_schema` is available from the authenticated detail route. Unknown keys fail HTTP 422. The recorded private GPU E2E runs confirm real text generation, but **do not establish conformance of every generation option across all engines**; the CPU mock does not apply generation options. No native JSON-constrained decoding, tool calling, reasoner controls or long-context fidelity is claimed.

Model alias resolution occurs at acceptance, not at GET time. Each job stores the immutable resolved model ID. The six recorded private L40S E2E configurations document upstream revisions, quantization and runtime details in their implementation/evidence; these are not an attestation of another installation. New GPU deployments should pin and independently verify the actual weight revision, quantization and runtime image digest, ideally in an auditable deployment manifest. Changing an alias must be an audited operation and must not rewrite already accepted jobs. Fallback is disabled in the foundation.

## Per-model benchmark overrides (CPU contract)

`POST /v1/jobs/benchmarks` accepts both shared `model_config` defaults and optional `model_configs` keyed by **selected** model IDs. For example, `"model_config": {"temperature": 0.7}` plus `"model_configs": {"ornith_1_5_35b_a3b": {"max_output_tokens": 1024}}` preserves `temperature=0.7` for both models while changing only that model's token ceiling. Unknown model keys and unknown option names are rejected with HTTP 422. Only non-content effective configuration is stored as run metadata. In CPU mock mode, raw prompts and caller-provided `stop` values are not persisted; the full request still affects idempotency. Options are validated but **not used by a live model engine**. Runtime-specific capabilities must be independently verified before enabling GPU.
