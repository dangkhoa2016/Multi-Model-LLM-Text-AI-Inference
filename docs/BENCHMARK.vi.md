# Hợp đồng benchmark — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](BENCHMARK.md) | **Tiếng Việt**


`POST /v1/jobs/benchmarks` dành cho phép so sánh **ít nhất hai model khác nhau sau khi resolve alias**, yêu cầu `opt_in=true`. Payload cần UUID `request_id`, danh sách `models`, `messages`, `max_gpu_seconds` là số nguyên dương không bị trần bởi ứng dụng. Bản hiện tại **chỉ chạy CPU mock tổng hợp**; `max_gpu_seconds` là tham số chính sách tương lai, chưa có reserve GPU hoặc số liệu sử dụng thật.

## Options riêng theo model

```json
{
  "request_id": "15f42dc0-2754-4ef1-86db-0f6f02d71999",
  "purpose": "comparison",
  "models": ["ornith_1_5_35b_a3b", "nanbeige4_3_33b"],
  "messages": [{"role": "user", "content": "So sánh câu trả lời ứng viên."}],
  "model_config": {"temperature": 0.7, "max_output_tokens": 512},
  "model_configs": {"ornith_1_5_35b_a3b": {"max_output_tokens": 1024}},
  "opt_in": true,
  "max_gpu_seconds": 120
}
```

Metadata từng run lưu cấu hình hiệu lực. Ở mock, các thông số chỉ được **validate và ghi nhận**, chưa tác động lên model thật. Model/option không biết trả 422; catalog không chứng minh GPU compatibility. Lặp lại request ID và payload giữ tính idempotency; không tự retry khi kết quả bất định.

Khi đã được phê duyệt chạy GPU và có runtime thật, báo cáo token input/output, timing, cơ sở tính chi phí, cold/warm state, VRAM được lấy mẫu và provenance/revision của model, nêu rõ đơn vị và phương pháp đo. Không bịa số đo, không xếp hạng model dựa trên output giả lập, không xem health endpoint là benchmark.
