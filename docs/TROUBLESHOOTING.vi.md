# Khắc phục sự cố — Tiếng Việt

[English](TROUBLESHOOTING.md) · [Vận hành](OPERATIONS.vi.md)

| Triệu chứng | Kiểm tra an toàn | Hướng xử lý |
|---|---|---|
| Gateway từ chối khởi động trên PostgreSQL | Kiểm tra Alembic revision, tables/columns và URL writer riêng tư | Backup, chạy migration đã review; không `stamp` schema không rõ nguồn gốc |
| HTTP 401 | Kiểm tra token đúng client và đúng Secret môi trường, không ghi ra log | Stage token mới, reload và xác minh GET đã xác thực |
| HTTP 429 vì lockout | Đọc `Retry-After` | Không tiếp tục thử token sai; khóa peer khác với quota DB |
| HTTP 429 vì quota | Kiểm tra jobs/day, model-runs/day, polling/minute và pending model | Giảm tải/chờ; không xóa uncertain jobs chỉ để vượt hạn mức |
| Mất phản hồi POST | GET `/v1/jobs/by-request/{request_id}` bằng token client cũ | Nếu job còn lưu, tái sử dụng `job_id`, không tự tạo UUID mới |
| `dispatch_uncertain` hoặc `execution_uncertain` | Chạy operator `snapshot`/`reconcile` không có `--apply` | Đối chiếu log, phân loại có kiểm soát, không retry mù quáng |
| Attempt thất bại | Xác nhận trạng thái `failed`, attempt mới nhất và client sở hữu | Chỉ retry qua POST có điều kiện, có giới hạn lượt |
| CPU mock trả văn bản giả lập | Kiểm tra `mock=true`, `result.synthetic=true` | Đây là hành vi chủ đích, không dùng làm quyết định tài chính |
| `/health` tốt nhưng job lỗi | Health không chứng minh DB/GPU đã sẵn sàng | Kiểm tra owner metrics, schema PostgreSQL và credentials |

Không có CLI nào ở trên tự chạy GPU. Mọi deployment nhà cung cấp cần được chọn và nghiệm thu riêng.
