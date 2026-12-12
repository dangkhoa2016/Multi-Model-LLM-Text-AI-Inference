# Hợp đồng API — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](API_CONTRACT.md) | **Tiếng Việt**


Mode `mock` mặc định trả kết quả CPU giả lập. Các mode GPU riêng nhận request sinh văn bản một model trong giới hạn cho phép. Catalog công khai mô tả cấu hình. Xem [phạm vi kiểm chứng](VALIDATION.vi.md) để đối chiếu kết quả triển khai và [hướng dẫn triển khai](DEPLOYMENT.vi.md) để xem giới hạn theo mode.

Biến `LLM_TEXT_API_BEARER_TOKEN` phía server là token owner. Client hoặc notebook có thể dùng token riêng theo phạm vi quyền với cùng tên biến cục bộ; tên biến không quyết định quyền owner.

## Endpoint công khai

| Endpoint | Mô tả |
|---|---|
| `GET /?lang=vi` | Landing page EN/VI |
| `GET /health` | Trạng thái và phiên bản của gateway. Mode GPU trả `component=gpu_gateway`. `gpu_checked=false` |
| `GET /v1/models` | Chế độ `modal`: danh sách model được bật qua `LLM_TEXT_ENABLED_MODELS`; mock và mode cũ giữ danh mục tương thích ba ID. Metadata cấu hình, không kiểm tra GPU. |
| `GET /docs/api` | Trang HTML mô tả API tĩnh |

Các endpoint khác thuộc `/v1/*` yêu cầu Bearer token của owner hoặc client được cấu hình qua SHA-256. `GET /v1/models/{model_id}` trả options schema; `GET /v1/ops/metrics` chỉ dành cho owner, không trả raw prompt hoặc dữ liệu người dùng. Client không được xem job của client khác (404).

## Gửi yêu cầu

```bash
export API_BASE='http://127.0.0.1:8000'
export REQUEST_ID="$(python -c 'import uuid; print(uuid.uuid4())')"
export IDEMPOTENCY_KEY="$(python -c 'import uuid; print(uuid.uuid4())')"
curl -fsS -X POST "$API_BASE/v1/jobs/generations" \
  -H "Authorization: Bearer $LLM_TEXT_API_BEARER_TOKEN" \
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
  "model": "nanbeige4_3_33b",
  "purpose": "query_planning",
  "messages": [
    {"role": "system", "content": "Return a validated query plan only."},
    {"role": "user", "content": "Lọc các khoản chi thực phẩm tháng 10/2026 trên 200.000 đồng."}
  ],
  "response_format": {"type": "json_schema", "schema_id": "finance_query_plan_v1"},
  "model_config": {"temperature": 0, "max_output_tokens": 512},
  "context": {"locale": "vi", "today": "2026-11-15", "timezone": "Asia/Ho_Chi_Minh"}
}
```

`model_config` nhận `temperature` (0–2), `top_p` (lớn hơn 0 đến 1), `max_output_tokens` là số nguyên dương và danh sách `stop` tùy chọn. Nanbeige Q8 nhận `finance_query_plan_v1` qua job API với `purpose=query_planning`, context ngày bắt buộc, tối đa 512 token và danh sách `stop` rỗng. Job thành công trả `result.type=json`, `result.schema_id` và object đã kiểm tra trong `result.json`. Output sai hoặc bị cắt dẫn tới `execution_uncertain`. Kiểm tra chức năng có phạm vi giới hạn trên L40S đã xác minh schema và kỳ vọng ngữ nghĩa của ca kiểm tra; chưa chứng minh khả năng khái quát ngữ nghĩa. Trường không hỗ trợ trả HTTP 422. Không áp trần số messages, ký tự prompt hoặc kích thước body HTTP. Context thực của model, VRAM/RAM và nền tảng vẫn hữu hạn. `query_planning` và `report_narration` cần context ngày/timezone rõ ràng.

## Benchmark mock

`POST /v1/jobs/benchmarks` nhận ít nhất hai model khác nhau, `opt_in=true`, `max_gpu_seconds` là số nguyên dương không có trần do gateway đặt. Có thể gửi `model_config` chung và `model_configs` riêng theo từng model đã chọn; option không khai báo hoặc model không được chọn trả 422. Trong chế độ CPU mock, các chuỗi `stop` vẫn được validate và tham gia đối chiếu idempotency, nhưng không lưu vào database và không trả về trong `effective_model_config`; trường này chỉ chứa cấu hình không phải nội dung người dùng. Mock engine không dùng `stop`. Cấu hình còn lại và số attempt được lưu trong metadata run. Benchmark hiện dùng CPU mock và tiêu thụ 0 giây GPU. Trong mode GPU riêng, endpoint trả HTTP 422. Gateway không áp quota GPU theo số lượt request. Chất lượng model cần benchmark riêng.

## Trạng thái và lỗi

State contract phân biệt `queued`, `dispatching`, `running`, `dispatch_uncertain`, `execution_uncertain`, `failed`, `completed` và `partial_failed` ở job. Mock hoàn tất đồng bộ. Trong mode CPU, retry chỉ dành cho run đã xác nhận `failed` mới nhất qua `POST /v1/jobs/{job_id}/runs/{run_id}/retry`. Trong mode GPU riêng, route này trả HTTP 409. Không tự retry uncertain. Chưa có heartbeat/lease worker GPU. HTTP: 401 auth, 404 không tồn tại/không có quyền, 409 idempotency, 422 schema, 429 rate/lockout (`Retry-After`). Ba lần xác thực sai trong 5 phút làm khóa ASGI peer 15 phút, state dùng chung qua Redis khi hosted (local dùng bộ nhớ). Redis không khả dụng trả HTTP 503 và `Retry-After: 2`, không tự chuyển về local. Xem [Bảo mật](SECURITY.vi.md), [Độ tin cậy async](ARCHITECTURE.vi.md#vòng-đời-job-và-khôi-phục) và [Query plans](FINANCE_QUERY_PLANS.vi.md).

## Bảo vệ gateway và metrics

Gateway chỉ giới hạn tần suất truy cập công khai/ẩn danh; inference đã xác thực không bị quota tốc độ (mặc định 120/2.000 request/phút). Lockout riêng: ba lần sai trong năm phút khiến peer bị khóa 900 giây. HTTP 429 kèm `Retry-After`; response nhạy cảm dùng `Cache-Control: no-store` và security headers. Gateway không dùng forwarded headers do client tự khai báo để xác định peer.

Gateway hosted trả HTTP 503 với `Retry-After: 2` nếu backend bảo mật dùng chung không khả dụng; không chuyển sang limiter cục bộ.

Owner-only `GET /v1/ops/metrics` trả số job theo trạng thái DB và thống kê HTTP của **từng gateway process**. Các trường gồm `http_metrics_scope=gateway_process_only`, `http_requests_total`, `http_status_counts`, `route_counts`, `pre_route_rejection_reasons`, `http_latency_ms_mean`, `http_latency_ms_max`, `uptime_seconds`, `audit_events_dropped`. Nhóm route có danh sách cố định, không nhận URL hoặc client ID tùy ý làm metric label. Đây **không phải** thống kê toàn cluster; khi restart process các bộ đếm HTTP sẽ reset. Xem [Bảo mật](SECURITY.vi.md) và [Vận hành](OPERATIONS.vi.md).

Access audit tối thiểu ở mức INFO có thể bật bằng `LLM_TEXT_ACCESS_AUDIT_ENABLED=1`; số bản ghi mỗi phút bị giới hạn. [Script xoay vòng token](TOKEN_ROTATION.vi.md) thay owner hoặc stage/finalize digest client trên `.env` private local, không tự thay Secret cloud hoặc restart deployment.

## Chat Completions cho văn bản

`POST /v1/chat/completions` dùng chung xác thực, phân quyền và job generation. Xem [tích hợp OpenCode và cách phục hồi](CLIENT_INTEGRATION.vi.md#opencode-cli-và-chat-completions-cho-văn-bản) để biết định dạng, các tùy chọn hỗ trợ và hành vi khi hết thời gian chờ.


## Streaming trực tiếp qua PostgreSQL

Đặt `LLM_TEXT_LIVE_POSTGRESQL_DSN` trong secret cơ sở dữ liệu của cả gateway và worker Nanbeige Q8. Dùng kết nối PostgreSQL trực tiếp giữ được session LISTEN. Triển khai cục bộ có thể cài extra `live`. Header `X-LLM-Text-Streaming` phân biệt `provisional-relay` với `buffered` (SSE phát sau khi job đã hoàn tất bền vững). Listener và JobStore phải dùng cùng database, được xác minh bằng advisory lock challenge tạm thời; không cần thay đổi schema hoặc thêm dịch vụ.

Thông báo chứa ciphertext được xác thực, gắn với claim đang chạy và run ID. Nội dung provisional không được ghi vào kết quả terminal. Relay chỉ phát finish chunk và [DONE] sau khi xác minh văn bản đã commit khớp phần đã phát. Khi stream lỗi, không trả chẩn đoán provider; dùng Location với xác thực để tra cứu. Khi ngắt kết nối, listener đóng nhưng job vẫn chạy; không tự phát lại, hủy job hoặc phát lại các sự kiện provisional đã bỏ lỡ. Các delta provisional được gộp thành lô có giới hạn (delta đầu phát ngay, các delta sau flush khoảng 512 ký tự hoặc một cửa sổ thời gian ngắn, phần cuối flush trước commit terminal) để vòng relay không lấn át quá trình sinh. Deadline đồng bộ/stream mặc định 240 giây (`LLM_TEXT_CHAT_WAIT_SECONDS`, 10–240) và timeout gateway function được căn chỉnh 300 giây.

Có thể dùng `LLM_TEXT_LIVE_FROM_DATABASE_URL=1` trên cả gateway và Nanbeige nếu runtime URL đã xác minh hỗ trợ direct-session; không dùng với transaction pooler.

Worker khởi động llama-server đã ghim sau claim hợp lệ đầu tiên. Transport kiểm tra tổng token tối đa 16.384, với deadline inference 480 giây và timeout đọc 60 giây. Các lượt dùng cùng lần nạp model có cùng `metrics.runtime_load_id`. Cấu hình worker giữ tối đa một container, có thể scale về 0, với cửa sổ scale-down 60 giây. Kiểm tra chức năng ghi nhận ba provider invocation độc lập dùng chung runtime đã nạp và nội dung provisional xuất hiện trước khi lưu bền vững kết quả. Streaming text qua HTTPS cũng đã được kiểm chứng. Các kiểm tra này không xác lập SLA production.

## Telemetry inference tùy chọn

Với job GPU mới trên schema PostgreSQL dùng chung, `total_ms` tính từ lúc tiếp nhận đến timestamp hoàn tất thành công; `queue_ms` tính từ lúc tiếp nhận đến khi worker bắt đầu theo fencing (gồm dispatch và lịch chạy provider). Cả hai dùng `clock_timestamp()` của PostgreSQL, không dùng đồng hồ host, không gồm commit cuối và polling phía client. Job lịch sử và CPU mock không có metric lifecycle mới. Timestamp thiếu hoặc đảo thứ tự không được coi là số đo. Đây là đồng hồ thời gian thực dùng chung của database, không phải đồng hồ monotonic qua failover hoặc điều chỉnh thời gian.

Timing native là tùy chọn. llama.cpp b12464/b12282 báo prefill của slot đến lúc lấy mẫu token đầu, số token prompt đã xử lý (`prefill_tokens`), khoảng sinh và số token sau token đầu (`decode_steps`). `reading_tokens_per_s` dùng số token prompt đã xử lý; `decode_tokens_per_s` dùng số token sinh sau token đầu. `engine_ttft_ms` tính từ khi slot bắt đầu đến mẫu đầu tiên; `engine_tpot_ms` lấy khoảng sinh từ token đầu đến token cuối chia cho số token sau token đầu. Strata báo timing đọc prompt/decode và rate native; tử số writing native có thể khác API completion tokens nên giữ rate native, không tính lại. Decode steps và TTFT/TPOT engine của Strata chưa có theo hợp đồng timing native tương ứng. Timing engine không phải độ trễ client và VRAM quan sát không phải đỉnh. Các field chỉ bổ sung; thiếu số đo không phải bằng 0, không backfill evidence cũ, và test fixture CPU không xác nhận coverage GPU thực tế.

Các trường lifecycle runtime là tùy chọn. `runtime_startup_seconds` đo từ lúc khởi chạy subprocess đến khi xác minh sẵn sàng, bằng 0 khi tái sử dụng runtime; không phải thời gian khởi động lạnh container của provider. `runtime_reused` mô tả việc dùng lại engine, không phải câu trả lời từ cache. Với runtime SSE duy trì lâu dài, `inference_http_seconds` gồm thời gian tiêu thụ stream và backpressure, không gồm khởi tạo và kiểm tra định danh; không thể đồng nhất với HTTP buffered hoặc thời gian decode native.
