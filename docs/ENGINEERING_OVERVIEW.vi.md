# Tổng quan kỹ thuật

> 🌐 Language / Ngôn ngữ: [English](ENGINEERING_OVERVIEW.md) | **Tiếng Việt**

## Mục tiêu
Gateway HTTP không phụ thuộc model giữa client tin cậy và worker ngôn ngữ. Mặc định dùng CPU mock, với các mode GPU riêng cần bật chủ động.

## Kiến trúc
FastAPI kiểm tra request có cấu trúc và quyền sở hữu theo client. PostgreSQL lưu job bền vững, runs và trạng thái phục hồi; bản ghi quota-window lịch sử chỉ giữ để tương thích, không còn chặn inference đã xác thực. Registry chỉ chứa metadata model ứng viên. Một lượt thử Modal trong môi trường riêng đã chạy worker CPU mock tùy chọn; mặc định vẫn là mock nội bộ.

Rails giữ trách nhiệm truy vấn tài chính, quyền sở hữu Tag và phép tính số liệu. Dự án cung cấp mã nguồn. Xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) về kết quả L40S và các kiểm tra hiệu năng, production còn lại.

Xem [Kiến trúc](ARCHITECTURE.vi.md) và [Giấy phép](../models/LICENSES.vi.md).
