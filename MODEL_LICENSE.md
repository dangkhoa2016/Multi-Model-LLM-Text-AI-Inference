# Model licenses and upstream attribution

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](MODEL_LICENSE.vi.md)

## Source versus model rights

The [MIT License](LICENSE), copyright © 2026 Đăng Khoa <i.am@dangkhoa.dev>, covers original repository source and authored documentation. The MIT grant does not relicense model weights, GGUF quantizations, tokenizers or native inference runtimes; these remain third-party artifacts; no weights or binaries are distributed by this repository. This independent engineering project is not an official release of any model publisher.

## Pinned model declarations

| Model / artifact | License declaration at deployed revision | Upstream authority |
|---|---|---|
| [Qwen3.8-Flash-Next GGUF](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF/tree/f5d175de2cf7f720d45d6064019a81fcf056e986) | `other`; base Qwen Community License 1.0 | [Qwen base model](https://huggingface.co/Qwen/Qwen3.8-Flash-Next/tree/812d96e10a0dd82b69d749e68693698cf6c36daa), [original LICENSE](models/licenses/qwen-base-LICENSE.txt) |
| [Ornith-1.5-35B-A3B GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF/tree/12393612fd4f730ff5aadc23e9b8f9648aa49ceb) | MIT | [Ornith base model](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B/tree/10fbf86fed7ecee4a061f8b499a618f46001cac1); card declaration, no standalone LICENSE observed |
| [Nanbeige4.3-33B GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF/tree/27beacab2a230715a74d1817eb6c1c8e785c06a9) | Apache-2.0 | [Nanbeige base model](https://huggingface.co/Nanbeige/Nanbeige4.3-33B/tree/df919e1e2cf077a22204c78b6c826bf3db18bc08), [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| [Muse-Glimmer-30B GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF/tree/f7904564af4d624372d459825c1eaf23af73677c) | Apache-2.0 | [Meta base model](https://huggingface.co/meta-models/Muse-Glimmer-30B/tree/1297fd7dfeac4598948a5d15886968435c81c2b7), [original LICENSE](models/licenses/muse-base-LICENSE.txt) |

[Machine-readable provenance](models/licenses/provenance.json) records the exact metadata URLs, resolved revisions and SHA-256 of retrieved legal files. Base-model snapshots are reference authorities, not proof of the exact base snapshot used to derive a quantization.

## Operator obligations

- Retain applicable license and attribution notices on redistribution; comply with Apache-2.0 notice/modification obligations where applicable.
- Qwen Community License 1.0 includes conditions on prominent model attribution above specified commercial thresholds and separate licensing for covered commercial model-as-a-service or AI work-assistant businesses. Read the original legal text before enabling third-party access or commercial use.
- A declared model-card license does not replace complete license text, notices or a review of derivative provenance. No standalone LICENSE file was observed for the pinned GGUF repositories; do not assume unrestricted redistribution.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) and [Strata](https://github.com/Niko1221/Strata) declare MIT in their upstream license files; their licenses remain separate from this project. Review the corresponding pinned runtime revision/digest before redistributing it.

Read [third-party notices](models/THIRD_PARTY_NOTICES.md). The English upstream license texts are authoritative; the Vietnamese guide is explanatory, not a replacement legal instrument.


Model IDs: qwen3p8_flash_next, ornith_1_5_35b_a3b, nanbeige4_3_33b, muse_glimmer_30b.

## Before a new deployment or redistribution

1. Confirm the exact upstream repository, base-model attribution, quantizer, access conditions and license at the chosen **immutable** model revision.
2. Record artifact SHA-256, engine commit/image digest, tokenizer/chat-template versions, permitted usage and attribution requirements.
3. Retain the upstream copyright/license/NOTICE files when redistribution or license terms require them; do not mistake a link for permission to redistribute.
4. Review commercial and derivative-work limitations, especially Qwen Community License 1.0, with the responsible operator or legal reviewer.
5. Validate GPU behavior and safety in the intended deployment before offering access.

## License authority

Hugging Face API metadata was verified for all four pinned GGUF revisions. Ornith declares MIT, Nanbeige and Muse declare Apache-2.0, and the pinned Qwen card declares `other`. The separately inspected Qwen base LICENSE identifies Qwen Community License 1.0. Base-model metadata was resolved at its own revision, not asserted to be the precise base revision used for quantization.

See [revision metadata](models/licenses/provenance.json), [Qwen LICENSE](models/licenses/qwen-base-LICENSE.txt) and [Muse LICENSE](models/licenses/muse-base-LICENSE.txt). Retrieved legal texts are preserved byte-for-byte; no invented Ornith or Nanbeige copyright notices are supplied when the inspected source has no separate LICENSE file.
