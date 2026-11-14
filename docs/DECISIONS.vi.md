# Quyết định kiến trúc

> 🌐 Language / Ngôn ngữ: [English](DECISIONS.md) | **Tiếng Việt**

## Phạm vi mã nguồn đã chấp thuận — 1.0.0

Phiên bản 1.0.0 cung cấp gateway FastAPI ưu tiên CPU, schema chặt chẽ, metadata model ứng viên, xác thực Bearer theo client, job bền vững trên PostgreSQL, idempotency và CPU mock giả lập. Bản ghi quota-window lịch sử được giữ để tương thích nhưng không hạn chế inference đã xác thực. SQLite chỉ dùng cho phát triển local một process. Một request CPU mock đã chạy thành công qua Modal worker tùy chọn; sau đó gateway trở lại `mock`. Riêng sáu cấu hình L40S đã hoàn thành sinh văn bản E2E GPU thật: Qwen, Ornith Q6_K, Nanbeige Q6_K, Muse Q8_0 và hai biến thể Ornith/Nanbeige Q8_0 tùy chọn. Các request này xác nhận GPU thực thi, không chứng minh chất lượng model, throughput khi có tải hoặc production; xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md).

## Ranh giới an toàn cố ý

Mã nguồn không tự cho phép chi phí GPU hoặc triển khai production. Model weights và inference engine upstream có giấy phép riêng. Chưa có HTTP rate limit phân tán, cơ chế lease/heartbeat cho GPU remote đã nghiệm thu, mã hóa prompt tự động hoặc tự động retention job. Rails đã xác thực vẫn phải tự truy cập và tính toán dữ liệu tài chính.

## Các quyết định cần phê duyệt riêng

Trước khi triển khai instance GPU mới hoặc mở ingress công khai cần kiểm tra revision/license model, ngân sách phần cứng, backup/retention, vòng đời worker, danh tính ingress, bảo vệ trước xác thực dùng chung và rollback. Chỉ việc công bố repository hoặc ghi tên model trong catalog không nghiệm thu GPU ở một deployment khác; sáu cấu hình L40S đã có biên bản riêng trong [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md).
