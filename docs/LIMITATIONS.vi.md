# Giới hạn hiện tại

> 🌐 Language / Ngôn ngữ: [English](LIMITATIONS.md) | **Tiếng Việt**

Gateway mặc định dùng CPU mock. Worker GPU dành cho triển khai riêng và chỉ chạy khi chủ động chọn mode tương ứng. Catalog công khai mô tả cấu hình model. Xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) để biết bằng chứng triển khai từng model và [danh mục model](MODEL_CATALOG.vi.md) để đối chiếu revision trọng số.

Các mục chưa nghiệm thu gồm chất lượng đầu ra, throughput khi có tải, chi phí USD thực tế và SLA production. HTTP rate limit, khóa xác thực, bộ đếm audit và giới hạn request đang xử lý áp dụng theo process. Heartbeat của worker GPU từ xa, mã hóa prompt lưu trữ và retention tự động chưa được triển khai.
