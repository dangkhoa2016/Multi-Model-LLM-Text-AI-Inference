# Độ tin cậy async — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](ASYNC_RELIABILITY.md) | **Tiếng Việt**


CPU: lưu metadata job bền vững bằng PostgreSQL/SQLite, owner, `request_id`, idempotency key, SHA và model ID đã resolve. Ràng buộc unique `(client_id, request_id)` và `(client_id, idempotency_key)` chống tạo lại job. Truy vấn bằng request ID giúp phục hồi khi mất POST acknowledgment. PostgreSQL dùng row lock client/model để bảo vệ idempotency và claim, không áp quota sử dụng; SQLite local phải chạy một process. Worker mock có claim/start/finish được bảo vệ bằng `claim_token`; chưa có heartbeat lease cho worker từ xa.

GPU riêng dùng claim fencing và định danh job bền vững trên một PostgreSQL dùng chung, không áp quota admission theo ngày ở ứng dụng. Heartbeat/lease của worker từ xa, ngân sách USD thực và hủy an toàn vẫn chưa nghiệm thu. Xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) cho kết quả nghiệm thu. CPU đã có attempt records, CAS fencing, trạng thái uncertain, reconcile theo thao tác operator và retention chỉ với job kết thúc; không tự retry khi kết quả bất định.

## Vòng đời run bền vững trên CPU

PostgreSQL khóa hàng client trước, sau đó khóa các hàng model theo thứ tự cố định. Mỗi attempt có khóa duy nhất `(job_id, model_id, attempt_count)`, `claim_token`, thời điểm dispatch/start và mã gọi provider nếu có. Worker phải thắng cập nhật có điều kiện khi start/finish; token sai hoặc attempt cũ không được hoàn tất. `dispatch_uncertain` và `execution_uncertain` không được xem là thất bại đã xác nhận. Route retry thủ công dành cho client sở hữu là `POST /v1/jobs/{job_id}/runs/{run_id}/retry`, chỉ nhận run **failed** mới nhất. Biến cũ `LLM_TEXT_MAX_RETRY_ATTEMPTS` không còn là quota admission inference.

Mặc định CPU mock chạy trong Gateway; một job `modal-cpu-mock` đã hoàn tất trên Modal trong môi trường riêng với worker call thực, claim/start/finish có fencing, `modal_call_id` lưu bền vững, replay idempotent và rollback về `mock`. Worker từ xa vẫn chỉ được bật khi operator phê duyệt. Worker GPU riêng dùng fenced claim. Heartbeat lease từ xa chưa được triển khai. CLI reconcile chỉ phân loại overdue run là uncertain; purge không xóa uncertain job. GitHub Actions đã cấu hình service PostgreSQL 15 để kiểm tra concurrency nhiều process, nhưng nghiệm thu tại local SQLite không thay thế được thử nghiệm PostgreSQL thật hoặc Modal.
