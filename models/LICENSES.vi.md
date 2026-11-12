# Giấy phép và nguồn gốc các model ứng viên

> 🌐 Language / Ngôn ngữ: [English](LICENSES.md) | **Tiếng Việt**

Danh mục ghi nguồn gốc và revision của các artifact dùng trong môi trường triển khai riêng. Repository không sao chép model weights, tokenizer, GGUF, engine, checkpoint hay nội dung giấy phép upstream. License khai báo trên model card chỉ là thông tin tham khảo, **không** chứng minh một artifact/revision cụ thể đủ điều kiện triển khai thương mại.

| Logical ID | Nguồn upstream | Giấy phép được upstream công bố | Tình trạng |
|---|---|---|---|
| `qwen3p8_flash_next` | [Unsloth GGUF](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF) ([Qwen gốc](https://huggingface.co/Qwen/Qwen3.8-Flash-Next)) | [Qwen Community License 1.0](https://huggingface.co/Qwen/Qwen3.8-Flash-Next/blob/main/LICENSE) của model gốc | Pin revision `f5d175de2cf7f720d45d6064019a81fcf056e986`, `UD-IQ4_XS` qua Strata. Đã ghi nhận E2E L40S trong môi trường triển khai riêng |
| `ornith_1_5_35b_a3b` | [ornith-ai/Ornith-1.5-35B-A3B-GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | MIT (công bố trên model card; cần đọc LICENSE upstream) | Pin revision `12393612fd4f730ff5aadc23e9b8f9648aa49ceb`, `Q6_K` qua llama.cpp. Đã ghi nhận E2E L40S trong môi trường triển khai riêng |
| `nanbeige4_3_33b` | [CVLTAI/Nanbeige4.3-33B-GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF), [model gốc](https://huggingface.co/Nanbeige/Nanbeige4.3-33B) | Apache-2.0 (công bố tại model/quantization card) | Pin revision `27beacab2a230715a74d1817eb6c1c8e785c06a9`, `Q6_K` qua llama.cpp. Đã ghi nhận E2E L40S trong môi trường triển khai riêng |
| `muse_glimmer_30b` | [meta-models/Muse-Glimmer-30B-GGUF](https://huggingface.co/meta-models/Muse-Glimmer-30B-GGUF) | Apache-2.0 (công bố trên model card) | Tùy chọn, đang tắt; không kèm weights |

Runtime riêng: [Strata](https://github.com/Niko1221/Strata/blob/main/LICENSE) công bố MIT; [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE) có MIT riêng. Một số dependency, codec và asset đi kèm runtime có thể có điều kiện khác.

## Trước khi triển khai instance mới hoặc phân phối lại

1. Xác nhận repository upstream, model gốc, người quantize, điều kiện truy cập và giấy phép tại **revision bất biến**.
2. Ghi SHA-256 artifact, engine commit/image digest, phiên bản tokenizer/chat template, cách sử dụng được phép và nghĩa vụ ghi công.
3. Giữ LICENSE/NOTICE/copyright của upstream khi việc phân phối và điều khoản yêu cầu; một liên kết không đồng nghĩa quyền phân phối.
4. Xem xét điều kiện thương mại và derivative, đặc biệt với Qwen Community License 1.0.
5. Với mỗi instance mới, kiểm tra chức năng GPU, hiệu năng và an toàn trong chính môi trường đó sau khi được phê duyệt. Kết quả E2E trong bảng ghi nhận các lượt chạy trong môi trường triển khai riêng của dự án.

Xem [thông báo bên thứ ba](THIRD_PARTY_NOTICES.vi.md) và các liên kết giấy phép upstream ở trên.
