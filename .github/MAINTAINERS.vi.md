# Hướng dẫn review của maintainer

> 🌐 Language / Ngôn ngữ: [English](MAINTAINERS.md) | **Tiếng Việt**

Người duy trì: Đăng Khoa <i.am@dangkhoa.dev> ([GitHub](https://github.com/dangkhoa2016)).

## Review thay đổi

- Giữ từng commit code nhất quán về chức năng, tối đa khoảng 600 dòng thêm/xóa. Hai tài liệu EN/VI dài có thể vượt mục tiêu nếu tách làm giảm khả năng đọc.
- Tôn trọng ghi công tác giả và xác minh kết quả kiểm thử theo revision thực sự được kiểm tra.
- Bổ sung cả hai ngôn ngữ với link chuyển hai chiều và kiểm tra đường dẫn nội bộ.
- Kiểm thử CPU, PostgreSQL và cấu trúc mã nguồn trước khi cập nhật nhánh phát hành. Tận dụng bằng chứng GPU theo revision đã kiểm thử; không chạy GPU chỉ vì thay đổi tài liệu.
- Không commit credential, log riêng thô, model weights hoặc file không liên quan. Xem [bảo mật](SECURITY.vi.md) và [giấy phép model](../MODEL_LICENSE.vi.md).

CircleCI là CI tự động; workflow GitHub Actions hiện có chạy thủ công. Xem [hướng dẫn đóng góp](CONTRIBUTING.vi.md), [hỗ trợ](SUPPORT.vi.md) và [mục lục tài liệu](../docs/README.vi.md).
