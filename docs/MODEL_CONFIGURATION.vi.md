# Cấu hình model — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](MODEL_CONFIGURATION.md) | **Tiếng Việt**


Catalog công bố các tùy chọn gateway hỗ trợ: `temperature` 0..2 (mặc định 0), `top_p` lớn hơn 0 đến 1 (mặc định 1), `max_output_tokens` là số nguyên dương không có trần ứng dụng (mặc định 512), `stop` không bị trần số chuỗi hay độ dài. Context được suy ra từ runtime model, không bị khóa cứng bởi gateway. Endpoint detail có `model_config_schema`; field lạ bị 422. Các lượt E2E GPU riêng đã xác nhận sinh văn bản thật, **không** chứng minh mọi generation option hoạt động tương đương trên tất cả engine. Chế độ CPU mock chỉ kiểm tra tính hợp lệ của các tùy chọn, không áp dụng chúng để sinh câu trả lời. Runtime Nanbeige Q8 hỗ trợ giải mã JSON có ràng buộc trực tiếp cho schema đăng ký `finance_query_plan_v1` trên job API, với `purpose=query_planning`, ngữ cảnh ngày bắt buộc, tối đa 512 token đầu ra và danh sách `stop` rỗng. Phạm vi đã kiểm chứng này không mở rộng sang schema JSON tùy ý, các engine khác hay Chat Completions. Fixture context 16K của runtime không chứng minh độ chính xác tổng quát với context dài. Không tuyên bố hỗ trợ tool calling hay tùy chọn điều khiển suy luận. Xem [hợp đồng API](API_CONTRACT.vi.md) và [ma trận kiểm chứng](VALIDATION.vi.md).

Model ID được resolve khi accept job; lưu snapshot không đổi. Khi triển khai GPU mới, cần pin và xác minh độc lập revision, quantization và runtime image digest thực tế, tốt nhất trong manifest có thể audit. Remap alias tương lai phải có audit, không sửa job cũ. Hiện không tự fallback.

## Ghi đè cấu hình riêng cho mỗi model khi benchmark (hợp đồng CPU)

`POST /v1/jobs/benchmarks` nhận mặc định chung `model_config` và `model_configs` tùy chọn theo **model đã chọn**. Ví dụ `"model_config": {"temperature": 0.7}` với `"model_configs": {"ornith_1_5_35b_a3b": {"max_output_tokens": 1024}}` giữ `temperature=0.7` ở cả hai model và chỉ đổi giới hạn token ở Ornith. Model key/option không hợp lệ trả HTTP 422. CPU mock chỉ lưu metadata cấu hình không chứa nội dung người dùng theo từng run; raw prompt và giá trị chuỗi `stop` không được lưu. Toàn bộ request vẫn tham gia đối chiếu idempotency. Các options được validate nhưng **không chạy engine model thật**. Phải xác minh capability thực tế của từng runtime trước khi bật GPU.
