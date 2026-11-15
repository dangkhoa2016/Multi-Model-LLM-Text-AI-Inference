# Cấu hình model — Tiếng Việt

[English](MODEL_CONFIGURATION.md)

Catalog chỉ quảng bá options được gateway kiểm tra: `temperature` 0..2 (mặc định 0), `top_p` lớn hơn 0 đến 1 (mặc định 1), `max_output_tokens` 1..2048 (mặc định 512), `stop` tối đa 4 chuỗi dài không quá 100 ký tự. Endpoint detail có `model_config_schema`; field lạ bị 422. Chế độ mock **không** áp dụng cấu hình để sinh câu trả lời, chưa nghiệm thu engine GPU hay native JSON/tool calling/reasoning options.

Model ID được resolve khi accept job; lưu snapshot không đổi. Trước GPU cần pin revision/quant/runtime image digest. Remap alias tương lai phải có audit, không sửa job cũ. Hiện không tự fallback.

## Ghi đè cấu hình riêng cho mỗi model khi benchmark (hợp đồng CPU)

`POST /v1/jobs/benchmarks` nhận mặc định chung `model_config` và `model_configs` tùy chọn theo **model đã chọn**. Ví dụ `"model_config": {"temperature": 0.7}` với `"model_configs": {"ornith_1_5_35b_a3b": {"max_output_tokens": 1024}}` giữ `temperature=0.7` ở cả hai model và chỉ đổi giới hạn token ở Ornith. Model key/option không hợp lệ trả HTTP 422. Config hiệu lực được lưu theo run, không lưu raw prompt. Chế độ CPU mock chỉ validate và ghi metadata, **không chạy engine model thật**. Phải xác minh capability thực tế của từng runtime trước khi bật GPU.
