# Khắc phục sự cố — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](TROUBLESHOOTING.md) | **Tiếng Việt**


| Triệu chứng | Kiểm tra an toàn | Hướng xử lý |
|---|---|---|
| Gateway từ chối khởi động trên PostgreSQL | Kiểm tra Alembic `20261117_0002`, indexes/unique constraints và URL writer riêng tư | Backup và chạy migration đã review; không `stamp` schema không rõ nguồn gốc |
| HTTP 401 | Kiểm tra token đúng client và đúng Secret môi trường, không ghi ra log | Stage token mới, reload và xác minh GET đã xác thực |
| HTTP 429 vì lockout | Đọc `Retry-After` | Không tiếp tục thử token sai; khóa peer khác với quota DB |
| HTTP 429 do bảo vệ trước xác thực | Kiểm tra `Retry-After`, bộ đếm theo peer/process và nguồn IP từ ingress; inference đã xác thực không bị quota DB | Chờ theo thời gian được trả về; không tắt bảo vệ trước xác thực |
| HTTP 503 do database | Kiểm tra PostgreSQL, pool connection và timeout mà không lộ credential | Tôn trọng `Retry-After`, phục hồi database, đối soát request ID cũ trước khi gửi tác vụ mới |
| Mất phản hồi POST | GET `/v1/jobs/by-request/{request_id}` bằng token client cũ | Nếu job còn lưu, tái sử dụng `job_id`, không tự tạo UUID mới |
| Job còn `queued` sau lỗi dispatcher | Phục hồi request ID gốc và xác minh run **chưa từng được claim**; xem trước `recover-queued --job-id JOB_UUID --run-id RUN_UUID` | Chỉ cho phép `--apply` với CPU mock đủ điều kiện sau ngưỡng tuổi; không tự dispatch, replay run uncertain hoặc gọi provider |
| `dispatch_uncertain` hoặc `execution_uncertain` | Chạy operator `snapshot`/`reconcile` không có `--apply` | Đối chiếu log, phân loại có kiểm soát, không retry mù quáng |
| Attempt thất bại | Xác nhận trạng thái `failed`, attempt mới nhất và client sở hữu | Chỉ retry qua POST có điều kiện, có giới hạn lượt |
| CPU mock trả văn bản giả lập | Kiểm tra `mock=true`, `result.synthetic=true` | Đây là hành vi chủ đích, không dùng làm quyết định tài chính |
| `/health` tốt nhưng job lỗi | Health không chứng minh DB/GPU đã sẵn sàng | Kiểm tra owner metrics, schema PostgreSQL và credentials |

Không có CLI nào ở trên tự chạy GPU. Mọi deployment nhà cung cấp cần được chọn và nghiệm thu riêng.
