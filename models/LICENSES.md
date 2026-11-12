# Candidate model licenses and provenance

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](LICENSES.vi.md)

This inventory records the provenance and revisions of artifacts used in private deployments. No model weight, tokenizer, GGUF, engine, checkpoint or third-party license text is copied into this repository. A card's declared license is a reference, **not** evidence that a particular artifact, revision or derivative is cleared for commercial deployment.

| Logical ID | Upstream distribution | License declared by upstream | Status |
|---|---|---|---|
| `qwen3p8_flash_next` | [Unsloth GGUF](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF) ([Qwen base model](https://huggingface.co/Qwen/Qwen3.8-Flash-Next)) | [Qwen Community License 1.0](https://huggingface.co/Qwen/Qwen3.8-Flash-Next/blob/main/LICENSE) for the base model | Pinned revision `f5d175de2cf7f720d45d6064019a81fcf056e986`, `UD-IQ4_XS` via Strata. Private L40S E2E recorded |
| `ornith_1_5_35b_a3b` | [ornith-ai/Ornith-1.5-35B-A3B-GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | MIT (model card declaration; inspect upstream LICENSE) | Pinned revision `12393612fd4f730ff5aadc23e9b8f9648aa49ceb`, `Q6_K` via llama.cpp. Private L40S E2E recorded |
| `nanbeige4_3_33b` | [CVLTAI/Nanbeige4.3-33B-GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF), base [Nanbeige](https://huggingface.co/Nanbeige/Nanbeige4.3-33B) | Apache-2.0 (model/quantization card declarations) | Pinned revision `27beacab2a230715a74d1817eb6c1c8e785c06a9`, `Q6_K` via llama.cpp. Private L40S E2E recorded |
| `muse_glimmer_30b` | [meta-models/Muse-Glimmer-30B-GGUF](https://huggingface.co/meta-models/Muse-Glimmer-30B-GGUF) | Apache-2.0 (model card declaration) | Optional, disabled; no weight included |

Separate engines: [Strata](https://github.com/Niko1221/Strata/blob/main/LICENSE) declares MIT; [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE) has its own MIT license. Additional bundled dependencies, codecs and assets may have separate terms.

## Before a new deployment or redistribution

1. Confirm the exact upstream repository, base-model attribution, quantizer, access conditions and license at the chosen **immutable** model revision.
2. Record artifact SHA-256, engine commit/image digest, tokenizer/chat-template versions, permitted usage and attribution requirements.
3. Retain the upstream copyright/license/NOTICE files when redistribution or license terms require them; do not mistake a link for permission to redistribute.
4. Review commercial and derivative-work limitations, especially Qwen Community License 1.0, with the responsible operator or legal reviewer.
5. For a new deployment, obtain approval before verifying GPU behavior, performance and safety in that environment. The E2E results above cover runs in the project's private deployment.

See the [third-party notices](THIRD_PARTY_NOTICES.md) and original upstream license links above.
