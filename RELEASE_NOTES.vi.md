# Ghi chú phát hành

> 🌐 Language / Ngôn ngữ: [English](RELEASE_NOTES.md) | **Tiếng Việt**

## v1.0.0

Bản phát hành đầu tiên của gateway suy luận văn bản đa mô hình tự triển khai, dành cho các ứng dụng cần inference có xác thực, tác vụ bất đồng bộ lưu trữ bền vững và GPU runtime độc lập.

[Lịch sử thay đổi](CHANGELOG.vi.md)

## API suy luận

- FastAPI cung cấp tác vụ sinh văn bản và Chat Completions tương thích OpenAI cho văn bản, với lựa chọn model theo request và kiểm tra tham số sinh văn bản.
- Danh mục model công khai và endpoint chi tiết có xác thực, phân quyền job theo client. Xem [hợp đồng API](docs/API_CONTRACT.vi.md).

## Model runtime

- Bốn cấu hình chuẩn: Qwen3.8-Flash-Next UD-IQ4_XS (Strata); Ornith-1.5-35B-A3B, Nanbeige4.3-33B và Muse-Glimmer-30B Q8_0 (llama.cpp).
- Tái sử dụng engine trong container của từng model worker; tài nguyên và tham số runtime cấu hình độc lập.

## Streaming và đầu ra có cấu trúc

- Buffered SSE cho sinh văn bản; provisional SSE tùy chọn qua PostgreSQL đối với Nanbeige Q8.
- Nanbeige Q8 hỗ trợ cấu hình context 16K đã kiểm chứng và JSON schema kế hoạch truy vấn tài chính đã đăng ký, với ràng buộc grammar native. Đây là khả năng đầu ra có cấu trúc trong phạm vi cụ thể, không phải hỗ trợ JSON schema tùy ý.

## Độ tin cậy và bảo mật

- Tác vụ bền vững trên PostgreSQL, gửi idempotent, claim fencing, deadline chat có giới hạn, khôi phục qua GET và đối soát run stale đúng phạm vi, không tự replay khi kết quả chưa chắc chắn.
- Xác thực Bearer và quyền sở hữu job theo client; các replica gateway hosted dùng chung Redis cho rate limit request công khai và khóa xác thực, với TLS và fail-closed.

## Quan sát hệ thống và triển khai

- Telemetry lifecycle job và telemetry native của engine khi có, gồm tốc độ đọc/sinh token do engine báo cáo, TTFT/TPOT của llama.cpp, thời gian khởi tạo runtime và mẫu bộ nhớ GPU. Chỉ số không hỗ trợ vẫn không có số đo.
- CPU mock cục bộ trên SQLite để tích hợp mà không cần GPU hay thông tin cloud; triển khai GPU riêng trên Modal với PostgreSQL dùng chung và Redis cho gateway. Autoscaling gateway và từng model worker cấu hình độc lập.

## Kiểm chứng

Lượt so sánh live trên NVIDIA L40S ngày 13/12/2026 hoàn thành 36/36 job trên bốn model, tổng 21.700 token trong 20 phút 17 giây, kết thúc tự nhiên và định danh runtime báo cáo khớp. Coverage telemetry trong phạm vi áp dụng: core 270/270, extended 585/585. Số liệu mô tả cấu hình đã đo, không xác lập chất lượng model tổng quát, thông lượng dưới tải, chi phí hay SLA production.

Xem [kiểm chứng và tái lập](docs/VALIDATION.vi.md) và [kết quả và phương pháp benchmark](docs/BENCHMARK.vi.md). Kiểm thử tự động áp dụng cho revision mã nguồn thực tế được kiểm tra.

## Tài liệu và giấy phép

Bắt đầu với [CPU quickstart](docs/CLIENT_INTEGRATION.vi.md#chạy-thử-với-curl), [kiến trúc](docs/ARCHITECTURE.vi.md) và [hướng dẫn triển khai GPU](docs/DEPLOYMENT.vi.md#triển-khai-gpu-riêng). Tài liệu song ngữ hướng dẫn tích hợp, bảo mật, vận hành và cấu hình. Mã nguồn gốc theo [MIT](LICENSE); [điều khoản model và runtime upstream](MODEL_LICENSE.vi.md) áp dụng riêng.
