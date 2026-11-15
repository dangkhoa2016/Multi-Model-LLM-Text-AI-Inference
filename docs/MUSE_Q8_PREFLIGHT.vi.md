# Muse-Glimmer-30B Q8_0 — tiền kiểm GPU riêng tư

> 🌐 Language / Ngôn ngữ: [English](MUSE_Q8_PREFLIGHT.md) | **Tiếng Việt**

Trạng thái: **GPU E2E riêng tư trên L40S PASS (22/11/2026 UTC)** với một request text giới hạn. Chưa nghiệm thu chất lượng, throughput tải hoặc chi phí USD.

Muse sử dụng GGUF từ `ggml-org/Muse-Glimmer-30B-GGUF`, không dùng bản text `Q4_K_M` của Meta. Model vẫn cần bật chủ động trong catalog mặc định; chỉ gateway riêng với mode `modal-gpu-muse` mới thực hiện inference.

| Thuộc tính | Giá trị cố định |
| --- | --- |
| Model ID | `muse_glimmer_30b` |
| Quantization | `Q8_0` |
| Repository | `ggml-org/Muse-Glimmer-30B-GGUF` |
| Revision | `f7904564af4d624372d459825c1eaf23af73677c` |
| Tệp | `Muse-Glimmer-30B-Q8_0.gguf` |
| Kích thước byte | `29612961088` |
| SHA-256 | `2c280b3334b8d980412cf26e1ef62b65cea293e99cce1a8d8b934aa17c2c0bce` |
| License | `apache-2.0` |
| GPU dự kiến | Một L40S 48 GB; VRAM quan sát 27.522 MiB (không phải peak) |
| Runtime | CUDA llama.cpp image được pin digest trong `modal_gpu_muse_p2.py` |

## Bằng chứng GPU E2E riêng tư — 22/11/2026 UTC

- PostgreSQL job: `31ce2c6c-41a1-45a7-879c-c7acf6eb51d1`, cả job và run đều `completed`, `mock=false`.
- Câu trả lời `READY`, input 62 tokens, output 92 tokens; worker elapsed 12,626 giây.
- VRAM quan sát: 27.522 MiB (không phải peak). Tệp Q8 đã được xác minh SHA-256 đầy đủ trên Modal Volume.
- Checkpoint/runtime: `ggml-org` Q8_0 đã pin revision ở trên; llama.cpp CUDA build 12282.
- Lần Muse đầu tiên phát hiện điều kiện quota toàn cục chỉ nhận ba GPU mode cũ. Đây là logic admission cũ; mã nguồn đã phát hành không còn áp quota job/GPU reservation cho client đã xác thực. Regression CPU kiểm tra admission hiện hành và fencing. Không gửi lại GPU request trùng.

## Trình tự tái lập kiểm thử

1. Kiểm tra bản build `llama-server` và hỗ trợ kiến trúc Muse, phải từ **b10353** trở lên.
2. Dùng lại Modal weights Volume riêng tư đã phê duyệt cho Muse Q8_0, **không tạo PostgreSQL database mới**.
3. Tải đúng tệp và revision vào Volume private, xác minh kích thước cùng SHA-256 thực tế; không đưa weights vào Git.
4. Kết nối database đã có `llm_text_staging` bằng `LLM_TEXT_DATABASE_URL`; kiểm tra Alembic schema hiện có; không có quota inference đã xác thực.
5. Deploy Muse worker private, không có public HTTP endpoint; chủ động bật GPU mode riêng.
6. Chạy một request text ngắn. Chỉ nghiệm thu khi PostgreSQL ghi `completed`, `mock=false`, có câu trả lời, số token, thời gian và VRAM.
7. Bước 6 đã được ghi nhận hoàn thành đối với deployment riêng ở trên; không suy rộng sang chất lượng, throughput hoặc instance khác.

`registry.py` vẫn giữ `optional=True` cho catalog mặc định. Trường `metadata_only` trong profile là quy ước của schema metadata; bằng chứng E2E riêng bên dưới chỉ áp dụng cho instance đã kiểm thử, không áp dụng tự động cho mọi deployment.

Nguồn: [File Q8](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF/blob/main/Muse-Glimmer-30B-Q8_0.gguf) · [Yêu cầu bản build llama.cpp](https://huggingface.co/meta-models/Muse-Glimmer-30B-GGUF).
