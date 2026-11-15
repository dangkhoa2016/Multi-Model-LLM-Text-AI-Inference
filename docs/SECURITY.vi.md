# Bảo mật API và quyền riêng tư

[English](SECURITY.md) · [Xoay vòng token](TOKEN_ROTATION.vi.md)

## Bảo vệ request

- Các endpoint `/v1/*` riêng tư yêu cầu owner Bearer token hoặc token của từng client được so sánh với SHA-256 digest. **Chỉ** `GET /v1/models` trong `/v1/*` là công khai; `GET /`, `/docs/api`, `/health` cũng công khai và không kích hoạt GPU.
- Trước khi so sánh token hoặc đọc body, gateway giới hạn **request theo ASGI peer** và **toàn tiến trình** (mặc định tương ứng `120` và `2000` request/phút). Nếu vượt mức thì trả HTTP 429 kèm `Retry-After`. Cả public và protected endpoints đều sử dụng hạn mức CPU-local này.
- Độc lập với rate limit, **ba token sai trong năm phút** sẽ khóa ASGI peer **900 giây**, kể cả khi sau đó token hợp lệ. Bảng peer bị giới hạn dung lượng và không loại bỏ các peer đang bị khóa để nhường chỗ. Không tin `X-Forwarded-For` tự khai báo; cần cấu hình trusted proxy tại lớp ingress.
- Token dài 24–1024 ký tự ASCII in được. Danh sách digest SHA-256 từng client dùng `LLM_TEXT_CLIENT_KEY_HASHES_JSON={"rails_client":["64-ký-tự-sha256-chữ-thường"]}`. Digest trùng giữa các client hoặc trùng với owner khiến gateway từ chối khởi động.
- Middleware xác thực trước khi đọc body POST; giới hạn mặc định 128 KiB bao gồm request dạng stream không có `Content-Length`. Lỗi validation không kèm nội dung gốc; model option sai bị từ chối với HTTP 422. Không chấp nhận `client_id` do client tự khai báo.
- Quyền đọc job và phục hồi qua `request_id` chỉ thuộc client ID đã xác thực. Owner không tự xem được job client khác; endpoint metrics chỉ dành cho owner.

## Audit truy cập và metrics vận hành

`GET /v1/ops/metrics` chỉ dành cho owner. Ngoài số lượng job trong DB, response trả thống kê có số nhóm cố định theo tiến trình: `http_requests_total`, `http_status_counts`, `route_counts`, `pre_route_rejection_reasons`, latency HTTP trung bình/cao nhất quan sát được, uptime và `audit_events_dropped`. Đây **không phải** số lượng GPU jobs toàn hệ thống hay metrics đồng bộ giữa các replica. Số liệu HTTP mất khi process restart. Request gọi metrics chỉ được đếm sau khi kết xuất response.

Access audit được bật tùy chọn, chỉ ghi **nhóm route cố định**, HTTP method, status, thời gian đã giới hạn và mã từ chối cố định; không ghi URL nguyên bản, client ID, nội dung tài chính, token, prompt, request ID, hash hay thông điệp exception tùy ý. Bật `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` và cấu hình application logging ở mức INFO để lưu sự kiện. Biến `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` hạn chế số bản ghi; phần vượt mức chỉ cộng vào bộ đếm. Đây không phải audit storage chống sửa đổi hoặc đạt chuẩn compliance. Chỉ lưu log ở nơi riêng tư có chính sách retention.

Gateway đặt `Cache-Control: no-store` cho `/v1/*` và thêm các security headers như `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, CSP hạn chế. Nhà vận hành vẫn phải tự cấu hình HTTPS, trusted proxy, rà soát CSP và thời gian lưu logs.

## Phạm vi và giới hạn

Rate limit và lockout hiện vẫn **chỉ áp dụng trong một CPU gateway process**. Triển khai nhiều replica cần rate limiter ở trusted edge hoặc Redis/Valkey với atomic operations trước khi mở cho traffic không tin cậy. Admission per-client đã dùng PostgreSQL quota-row transaction nhưng **chưa có nghiệm thu thực tế với nhiều PostgreSQL gateway đồng thời**. SQLite chỉ dành cho local một process. Chưa có GPU reservation, worker lease, heartbeat hay hạn mức thanh toán cấp workspace.

Mock store hiện không lưu raw prompt; kết quả sinh ra chỉ là dữ liệu giả lập. Khi thêm inference thật cần thiết kế retention, mã hóa theo chính sách, execution fencing và giới hạn chi phí nhà cung cấp trước khi xử lý dữ liệu tài chính nhạy cảm. Không thực thi SQL/Ruby sinh bởi model; luôn kiểm tra lại bộ lọc trong Rails theo workspace được xác thực, giao dịch confirmed và logic Tag projection.

Đây là mã nguồn **tự triển khai**, không phải hệ thống xác thực doanh nghiệp, sản phẩm SaaS đa tenant hoàn chỉnh, chứng nhận bảo mật hoặc bảo đảm chi phí GPU.
