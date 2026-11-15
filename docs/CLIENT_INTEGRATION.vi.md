# Tích hợp client — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](CLIENT_INTEGRATION.md) | **Tiếng Việt**


Ứng dụng gọi **gateway tự triển khai** bằng HTTPS (trừ localhost). Không đặt token owner/client trong JavaScript phía trình duyệt, notebook công khai hoặc HTML. Mỗi backend được tin cậy có thể dùng Bearer token riêng, được map vào client ID ổn định bằng SHA-256 digest trong cấu hình riêng tư.

## Gửi, khôi phục và theo dõi job

1. Tạo UUIDv4 `request_id` và `Idempotency-Key` ổn định cho cùng một yêu cầu. Chọn model/alias có cấu hình; chỉ gửi dữ liệu đã được cho phép và giảm thiểu thông tin nhạy cảm.
2. Server Rails/client đáng tin cậy gọi `POST /v1/jobs/generations` hoặc benchmark có `opt_in=true`. HTTP 202 trả `job_id`, `status` và header `Location`. CPU mock có thể hoàn thành ngay nhưng **không phải suy luận AI thật**.
3. Nếu mất phản hồi POST, trước hết gọi **GET `/v1/jobs/by-request/{request_id}`**. Gửi lại đúng payload và key sẽ nhận lại job cũ, không dispatch thêm. Đổi nội dung với key cũ trả 409.
4. Poll **GET `/v1/jobs/{job_id}`** bằng token của **đúng client sở hữu**; tôn trọng 429/`Retry-After`. Polling job đã xác thực **không có quota theo phút trên PostgreSQL do ứng dụng đặt**. Dùng chu kỳ hợp lý/backoff khi job chưa terminal, dừng khi kết thúc hoặc outcome chưa rõ, và tôn trọng HTTP 429/`Retry-After` do cơ chế bảo vệ riêng (như khóa peer vì token sai). Owner token không vượt được phân quyền job client khác.
5. Chỉ retry thủ công **run CPU mới nhất đã thất bại xác định (`failed`)** bằng **POST `/v1/jobs/{job_id}/runs/{run_id}/retry`** với Bearer của đúng client sở hữu. Ứng dụng hiện **không áp giới hạn số attempt retry**: `LLM_TEXT_MAX_RETRY_ATTEMPTS` là biến legacy, không chặn retry CPU. GPU mode riêng trả HTTP 409 trên retry route này. Tuyệt đối không tự retry `dispatch_uncertain`/`execution_uncertain`; phải dùng quy trình reconciliation dành cho operator.

## Tích hợp Rails và dữ liệu tài chính

Rails kiểm soát quyền user/workspace và truy xuất giao dịch. Mọi `finance_query_plan_v1`/`finance_report_plan_v1` do LLM đề xuất phải được Rails validate lần nữa, kiểm tra Tag thuộc workspace và chỉ dùng truy vấn ActiveRecord allowlist. Tiền và tổng hợp tính bằng Rails/BigDecimal, chỉ dựa trên giao dịch confirmed/effective. Không chạy SQL/Ruby/tool call do model sinh ra. Không trao credential Rails hoặc database ledger cho model.

## Cấu hình an toàn

Giữ riêng token owner và từng client. Rotate client bằng stage/finalize để chuyển đổi token có kiểm soát; thay owner token có thể gián đoạn requests. Xem [Xoay vòng token](TOKEN_ROTATION.vi.md) và [Bảo mật](SECURITY.vi.md). `/health` và `/v1/models` chỉ là public metadata; chi tiết model và jobs/operations luôn yêu cầu Bearer.
