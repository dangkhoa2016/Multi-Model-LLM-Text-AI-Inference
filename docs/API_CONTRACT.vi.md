# Hợp đồng API — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](API_CONTRACT.md) | **Tiếng Việt**


Mode `mock` mặc định trả kết quả CPU giả lập. Các mode GPU riêng nhận request sinh văn bản một model trong giới hạn cho phép. Catalog công khai mô tả cấu hình. Xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) để đối chiếu kết quả triển khai và [hướng dẫn triển khai](DEPLOYMENT.vi.md) để xem giới hạn theo mode.

## Endpoint công khai

| Endpoint | Mô tả |
|---|---|
| `GET /?lang=vi` | Landing page EN/VI |
| `GET /health` | Trạng thái và phiên bản của gateway. Mode GPU trả `component=gpu_gateway`. `gpu_checked=false` |
| `GET /v1/models` | Ba model không tùy chọn và alias. Bốn backend GPU chính còn có Muse cần bật chủ động; Muse và hai bản Q8_0 không nằm trong catalog công khai. Chỉ optional model khớp private GPU mode đang bật mới có chi tiết model qua Bearer |
| `GET /docs/api` | Trang HTML mô tả API tĩnh |

Các endpoint khác thuộc `/v1/*` yêu cầu `Authorization: Bearer <TOKEN>`. `GET /v1/models/{model_id}` trả options schema; `GET /v1/ops/metrics` chỉ dành cho owner. Client không được xem job của client khác (404).

## Gửi yêu cầu

```bash
export API_BASE='http://127.0.0.1:8000'
export REQUEST_ID="$(python -c 'import uuid; print(uuid.uuid4())')"
export IDEMPOTENCY_KEY="$(python -c 'import uuid; print(uuid.uuid4())')"
curl -fsS -X POST "$API_BASE/v1/jobs/generations" \
  -H "Authorization: Bearer $LLM_TEXT_OWNER_TOKEN" \
  -H "Idempotency-Key: $IDEMPOTENCY_KEY" \
  -H 'Content-Type: application/json' \
  --data "{\"request_id\":\"$REQUEST_ID\",\"model\":\"finance_assistant\",\"purpose\":\"general_chat\",\"messages\":[{\"role\":\"user\",\"content\":\"Xin chào\"}]}"
```

POST mới trả 202 và header `Location`; gửi lại đúng payload và `request_id` trả 200 cùng `job_id`. Nếu tái sử dụng `request_id`/idempotency key với nội dung khác, trả 409. Khi mất phản hồi POST, **GET** `/v1/jobs/by-request/{request_id}` trước khi thực hiện bất kỳ hành động khác; không gửi POST mới mù quáng.

Kết quả mock có `mock=true`, `result.type=mock`, `result.synthetic=true`. **Không** dùng để báo cáo, tính toán hay đánh giá chất lượng model. Telemetry chưa đo được phải là `null`, không tạo số giả.

## Lập kế hoạch truy vấn tài chính

```json
{
  "request_id": "9d89c03e-b08b-4bb2-88f1-e0d65e5c29e7",
  "model": "finance_assistant",
  "purpose": "query_planning",
  "messages": [
    {"role": "system", "content": "Return a validated query plan only."},
    {"role": "user", "content": "Lọc các khoản chi thực phẩm tháng 10/2026 trên 200.000 đồng."}
  ],
  "response_format": {"type": "json_schema", "schema_id": "finance_query_plan_v1"},
  "model_config": {"temperature": 0, "max_output_tokens": 800},
  "context": {"locale": "vi", "today": "2026-11-15", "timezone": "Asia/Ho_Chi_Minh"}
}
```

`model_config` nhận `temperature` (0–2), `top_p` (lớn hơn 0 đến 1), `max_output_tokens` là số nguyên dương không có trần do gateway đặt, và chuỗi `stop` tùy chọn không có trần về số lượng/độ dài tại gateway. Option không biết → 422; chưa xác minh native reasoning/structured output. Không áp trần số messages, ký tự prompt hoặc kích thước body HTTP. Context thực của model, VRAM/RAM và nền tảng vẫn hữu hạn. `query_planning` và `report_narration` cần context ngày/timezone rõ ràng.

## Benchmark mock

`POST /v1/jobs/benchmarks` nhận ít nhất hai model khác nhau, `opt_in=true`, `max_gpu_seconds` là số nguyên dương không có trần do gateway đặt. Có thể gửi `model_config` chung và `model_configs` riêng theo từng model đã chọn; option không khai báo hoặc model không được chọn trả 422. Trong chế độ CPU mock, các chuỗi `stop` vẫn được validate và tham gia đối chiếu idempotency, nhưng không lưu vào database và không trả về trong `effective_model_config`; trường này chỉ chứa cấu hình không phải nội dung người dùng. Mock engine không dùng `stop`. Cấu hình còn lại và số attempt được lưu trong metadata run. Benchmark hiện dùng CPU mock và tiêu thụ 0 giây GPU. Trong mode GPU riêng, endpoint trả HTTP 422. Gateway không áp quota GPU theo số lượt request. Chất lượng model cần benchmark riêng.

## Trạng thái và lỗi

State contract phân biệt `queued`, `dispatching`, `running`, `dispatch_uncertain`, `execution_uncertain`, `failed`, `completed` và `partial_failed` ở job. Mock hoàn tất đồng bộ. Trong mode CPU, retry chỉ dành cho run đã xác nhận `failed` mới nhất qua `POST /v1/jobs/{job_id}/runs/{run_id}/retry`. Trong mode GPU riêng, route này trả HTTP 409. Không tự retry uncertain. Chưa có heartbeat/lease worker GPU. HTTP: 401 auth, 404 không tồn tại/không có quyền, 409 idempotency, 422 schema, 429 rate/lockout (`Retry-After`). Ba lần xác thực sai trong 5 phút làm khóa ASGI peer 15 phút, state process-local. Xem [Bảo mật](SECURITY.vi.md), [Độ tin cậy async](ASYNC_RELIABILITY.vi.md) và [Query plans](FINANCE_QUERY_PLANS.vi.md).

## Bảo vệ gateway và metrics

Gateway chỉ giới hạn tần suất truy cập công khai/ẩn danh; inference đã xác thực không bị quota tốc độ (mặc định 120/2.000 request/phút). Lockout riêng: ba lần sai trong năm phút khiến peer bị khóa 900 giây. HTTP 429 kèm `Retry-After`; response nhạy cảm dùng `Cache-Control: no-store` và security headers. Gateway không tin forwarded headers do client tự khai báo.

Owner-only `GET /v1/ops/metrics` trả số job theo trạng thái DB và thống kê HTTP của **từng gateway process**. Các trường gồm `http_metrics_scope=gateway_process_only`, `http_requests_total`, `http_status_counts`, `route_counts`, `pre_route_rejection_reasons`, `http_latency_ms_mean`, `http_latency_ms_max`, `uptime_seconds`, `audit_events_dropped`. Nhóm route có danh sách cố định, không nhận URL hoặc client ID tùy ý làm metric label. Đây **không phải** thống kê toàn cluster; khi restart process các bộ đếm HTTP sẽ reset. Xem [Bảo mật](SECURITY.vi.md) và [Vận hành](OPERATIONS.vi.md).

Access audit tối thiểu ở mức INFO có thể bật bằng `LLM_TEXT_ACCESS_AUDIT_ENABLED=1`; số bản ghi mỗi phút bị giới hạn. [Script xoay vòng token](TOKEN_ROTATION.vi.md) thay owner hoặc stage/finalize digest client trên `.env` private local, không tự thay Secret cloud hoặc restart deployment.
