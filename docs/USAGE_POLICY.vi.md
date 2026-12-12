# Chính sách sử dụng và tài nguyên

> 🌐 Language / Ngôn ngữ: [English](USAGE_POLICY.md) | **Tiếng Việt**

## Admission và giới hạn tài nguyên

Request generation và polling đã xác thực không bị quota số lượt ở tầng ứng dụng. HTTP in-flight chỉ dùng để quan sát. Rate limit cho endpoint công khai và khóa peer khi xác thực sai vẫn hoạt động. PostgreSQL bảo đảm quyền sở hữu, idempotency và claim fencing; không tự phát lại run chưa rõ kết quả.

Gateway không áp trần cứng tổng quát cho prompt, số message hoặc output tokens. Giới hạn context, bộ nhớ, transport timeout, schema của từng tính năng và năng lực runtime vẫn có hiệu lực. Llama.cpp dùng context theo metadata model; Strata chọn context runtime.

Modal quản lý tài nguyên và tính phí. Cấu hình container có thể điều chỉnh theo deployment; mặc định gateway và GPU worker scale-to-zero với tối đa một container mỗi function, CPU mock worker tối đa hai. Đây là giới hạn tài nguyên, không phải quota inference theo client. Ứng dụng không thực thi trần chi phí USD.

Xem [triển khai](DEPLOYMENT.vi.md), [bảo mật](SECURITY.vi.md) và [vận hành](OPERATIONS.vi.md). Các biến quota cũ chỉ được chấp nhận để tương thích cấu hình; không dùng chúng để kiểm soát admission.
