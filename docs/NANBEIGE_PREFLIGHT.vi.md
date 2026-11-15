# Nanbeige Q6_K — Tiền kiểm CPU và ghi nhận triển khai

> 🌐 Language / Ngôn ngữ: [English](NANBEIGE_PREFLIGHT.md) | **Tiếng Việt**

## Phạm vi

Trang này mô tả công cụ tiền kiểm chạy trên CPU và các mốc triển khai riêng của Nanbeige. Công cụ kiểm tra metadata, chat template và artifact có sẵn. Xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) để đối chiếu kết quả P2 theo model.

## Metadata upstream và checksum GGUF

| Hạng mục | Giá trị |
| --- | --- |
| Model ID | `nanbeige4_3_33b` |
| Quantization | `Q6_K` |
| Repository GGUF | `CVLTAI/Nanbeige4.3-33B-GGUF` |
| Revision GGUF | `27beacab2a230715a74d1817eb6c1c8e785c06a9` |
| File | `Nanbeige4.3-33B-q6_k.gguf` |
| Kích thước upstream công bố | `27174308576` bytes |
| SHA-256 LFS upstream công bố | `4b363aad9a6c5040ca3f53d6eb41123534759c8226c2c6a4fb7bcc92cbfe8768` |
| License công bố | Apache-2.0; còn phải kiểm tra đúng revision và điều khoản model gốc |
| Tokenizer | `Nanbeige/Nanbeige4.3-33B` |
| Tokenizer revision | `df919e1e2cf077a22204c78b6c826bf3db18bc08` |
| Trạng thái | Tiền kiểm CPU, checksum GGUF, smoke L40S và một lượt P2 E2E đã được ghi nhận |

Nguồn: https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF và https://huggingface.co/Nanbeige/Nanbeige4.3-33B

## Cách chạy

Chỉ kiểm tra profile offline, không gọi mạng:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py
```

Kiểm tra thêm metadata và tokenizer JSON online (không tải weights):

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --online-metadata --online-template
```

Xem trước lệnh llama-server localhost — **không thực thi** và không cần tải GGUF:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --weights-path /weights/nanbeige/Nanbeige4.3-33B-q6_k.gguf \
  --preview-command --ctx-size 2048 --gpu-layers 99
```

Chỉ sau khi đã có file thật, tự kiểm tra toàn bộ kích thước và SHA-256:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --weights-path /weights/nanbeige/Nanbeige4.3-33B-q6_k.gguf \
  --verify-weights
```

Tham số `--verify-weights` chỉ đọc file sẵn có; không tải file. `--preview-command` chỉ xuất mảng argv, không chạy process.

## Mốc lịch sử · smoke trực tiếp trên L40S

Ngày 21/11/2026, checkpoint Q6_K đã qua kiểm tra SHA-256 toàn bộ trên Colab và Modal Volume. Smoke trên L40S trả READY với 45 token đầu vào, 2 token đầu ra, VRAM quan sát 25.941 MiB và thời gian 18,626 giây, dùng `--jinja` và `enable_thinking=false`. App smoke tạm đã dừng với 0 task. Mốc này kiểm tra khả năng nạp trọng số và sinh văn bản trực tiếp.

## Mốc P2 · E2E qua gateway và PostgreSQL

Bản tổng hợp nghiệm thu đến ngày 21/11/2026 ghi nhận **một run Nanbeige hoàn thành** qua gateway FastAPI, worker L40S riêng và PostgreSQL dùng chung (Alembic `20261117_0002`). Xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) để đối chiếu bằng chứng và [triển khai](DEPLOYMENT.vi.md) để xem thiết lập được hỗ trợ.

- Mode `modal-gpu-nanbeige` cần bật `LLM_TEXT_GPU_NANBEIGE_ENABLED=1`. Gateway mặc định dùng `mock`.
- Worker dùng Modal app `multi-model-llm-text-nanbeige-q6k-p2`, Volume `multi-model-llm-text-nanbeige-q6k-p2-weights` và Secret `multi-model-llm-text-nanbeige-postgresql`. Secret của worker chỉ cần `LLM_TEXT_DATABASE_URL` trỏ đến cùng PostgreSQL database hiện có mà gateway và các GPU worker khác sử dụng. Mã gateway hiện tại đã bỏ quota đặt chỗ GPU theo ngày.
- Gateway sinh văn bản không còn trần 160 output tokens, 2.000 ký tự đầu vào hoặc một GPU container cho `nanbeige4_3_33b`. Worker vẫn dùng `retries=0` để tránh chạy lại khi kết quả GPU không rõ. Cần deploy lại Modal để áp dụng mã nguồn mới. Kết quả benchmark chất lượng và hỗ trợ `enable_thinking=true` vẫn cần đánh giá riêng.
