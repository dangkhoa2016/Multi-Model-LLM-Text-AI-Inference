# Danh mục model — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](MODEL_CATALOG.md) | **Tiếng Việt**


| Model ID | Nguồn ứng viên | Quant ban đầu | Runtime dự kiến | Hiện trạng |
|---|---|---|---|---|
| `qwen3p8_flash_next` | `unsloth/Qwen3.8-Flash-Next-GGUF` | `UD-IQ4_XS` | Strata v3.1 chọn `UD-IQ4_XS-v31`; L40S, RAM host 96 GiB | GPU E2E riêng tư PASS |
| `ornith_1_5_35b_a3b` | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `Q6_K` | llama.cpp; L40S | GPU E2E riêng tư PASS |
| `nanbeige4_3_33b` | `CVLTAI/Nanbeige4.3-33B-GGUF` | `Q6_K` | llama.cpp; L40S | GPU E2E riêng tư PASS |
| `muse_glimmer_30b` | [ggml-org/Muse-Glimmer-30B-GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF) | `Q8_0` | llama.cpp; L40S | GPU E2E riêng tư PASS; catalog mặc định bật chủ động |
| `ornith_1_5_35b_a3b_q8` | [Ornith GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q8_0` | llama.cpp; L40S | Q8 tùy chọn E2E PASS; không đổi mặc định Q6_K |
| `nanbeige4_3_33b_q8` | [Nanbeige GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q8_0` | llama.cpp; L40S | Q8 tùy chọn E2E PASS; không đổi mặc định Q6_K |

Bằng chứng triển khai riêng (đến 22/11/2026): cả bốn model chính và hai biến thể Ornith/Nanbeige Q8_0 tùy chọn đã PASS GPU E2E L40S. Các bản ghi PostgreSQL trước đó gồm 8 run Ornith Q6_K, 1 Nanbeige Q6_K và 1 Qwen. Tất cả dùng một PostgreSQL chung; xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) và [ứng viên Q8](Q8_CANDIDATES.vi.md). Qwen pin revision `f5d175de2cf7f720d45d6064019a81fcf056e986`, bốn shard GGUF (tổng 93.672.359.738 bytes) và digest image Strata; SHA-256 shard đã được kiểm tra khi tải, còn worker đối chiếu manifest và kích thước khi chạy. Không đóng gói weights. Các bài thử **không** chứng nhận chất lượng, throughput tải, độ đúng đắn tài chính, license model, chi phí USD thực hoặc production. Metadata `gpu_ready=false` trên `/v1/models` là cờ catalog tĩnh, **không** phải kết quả health check GPU và không phủ nhận kết quả E2E trong môi trường riêng. Alias `finance_assistant`/`query_planner` (Ornith), `report_analyst` (Nanbeige) chỉ là cấu hình ví dụ, không phải xếp hạng chất lượng.
