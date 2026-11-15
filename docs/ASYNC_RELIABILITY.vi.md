# Độ tin cậy async — Tiếng Việt

[English](ASYNC_RELIABILITY.md)

CPU: lưu metadata job bền vững bằng PostgreSQL/SQLite, owner, `request_id`, idempotency key, SHA và model ID đã resolve. Ràng buộc unique `(client_id, request_id)` và `(client_id, idempotency_key)` chống tạo lại job. Truy vấn bằng request ID giúp phục hồi khi mất POST acknowledgment. PostgreSQL dùng row lock quota theo client; SQLite local phải chạy một process. Worker mock có claim/start/finish được bảo vệ bằng `claim_token`; chưa có heartbeat lease cho worker từ xa.

Chưa có GPU worker, heartbeat/lease của worker từ xa, dự toán ngân sách GPU và cancellation an toàn. CPU đã có attempt records, CAS fencing, trạng thái uncertain, reconcile theo thao tác operator và retention chỉ với job kết thúc; không tự retry khi kết quả bất định.

## Vòng đời run bền vững trên CPU

PostgreSQL khóa hàng client trước, sau đó khóa các hàng model theo thứ tự cố định. Mỗi attempt có khóa duy nhất `(job_id, model_id, attempt_count)`, `claim_token`, thời điểm dispatch/start và mã gọi provider nếu có. Worker phải thắng cập nhật có điều kiện khi start/finish; token sai hoặc attempt cũ không được hoàn tất. `dispatch_uncertain` và `execution_uncertain` không được xem là thất bại đã xác nhận. Route retry thủ công dành cho client sở hữu là `POST /v1/jobs/{job_id}/runs/{run_id}/retry`, chỉ nhận run **failed** mới nhất và giới hạn bởi `LLM_TEXT_MAX_RETRY_ATTEMPTS`.

Mặc định CPU mock chạy đồng bộ; `modal-cpu-mock` có worker từ xa tùy chọn, chưa nghiệm thu trên Modal. Chưa có worker GPU hoặc heartbeat lease. CLI reconcile chỉ phân loại overdue run là uncertain; purge không xóa uncertain job. GitHub Actions đã cấu hình service PostgreSQL 15 để kiểm tra concurrency nhiều process, nhưng nghiệm thu tại local SQLite không thay thế được thử nghiệm PostgreSQL thật hoặc Modal.
