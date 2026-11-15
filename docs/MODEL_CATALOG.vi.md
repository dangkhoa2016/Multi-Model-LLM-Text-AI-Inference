# Danh mục model — Tiếng Việt

[English](MODEL_CATALOG.md)

| Model ID | Nguồn ứng viên | Quant ban đầu | Runtime dự kiến | Hiện trạng |
|---|---|---|---|---|
| `qwen3p8_flash_next` | Qwen3.8-Flash-Next qua [Strata model guide](https://github.com/Niko1221/Strata/blob/main/docs/MODELS.md) | `UD-IQ4_XS` | Strata, L40S + hard 96 GiB RAM | chỉ cấu hình |
| `ornith_1_5_35b_a3b` | [ornith-ai/Ornith-1.5-35B-A3B-GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q6_K` | llama.cpp, L40S | chỉ cấu hình |
| `nanbeige4_3_33b` | [CVLTAI/Nanbeige4.3-33B-GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q6_K` | llama.cpp, L40S | chỉ cấu hình |
| `muse_glimmer_30b` | [meta-models/Muse-Glimmer-30B-GGUF](https://huggingface.co/meta-models/Muse-Glimmer-30B-GGUF) | `Q4_K_M` | tùy chọn, chưa bật | không phục vụ |

Chưa xác minh revision, file SHA, runtime image digest, license, chất lượng, tốc độ, chi phí hay khả năng chạy trong VRAM. Không đính kèm weights. Trước khi bật GPU cần kiểm đúng artifact, license/chat template, engine và benchmark riêng. `finance_assistant`/`query_planner` hiện ánh xạ tạm tới Ornith, `report_analyst` tới Nanbeige **chỉ để phát triển**, không phải kết luận model tốt nhất.
