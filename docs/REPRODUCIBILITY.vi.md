# Tái lập kiểm thử

> 🌐 Language / Ngôn ngữ: [English](REPRODUCIBILITY.md) | **Tiếng Việt**

Từ checkout sạch dùng Python 3.11/3.12 và cách cài CPU trong [Triển khai](DEPLOYMENT.vi.md). Chạy offline tests, lint và kiểm tra cấu trúc; không cần GPU hay weights. Kiểm thử PostgreSQL đa process yêu cầu database **riêng biệt** PostgreSQL 15 đã chạy Alembic. Ghi commit SHA, phiên bản dependency và CI run.

[Notebook GPU API](../notebooks/gpu_api_comparison.ipynb) so sánh phản hồi thật từ các gateway GPU riêng đã cấu hình. Để tái lập, ghi ID đề bài, revision model và cấu hình sinh cùng các số đo.


**Bằng chứng dependency:** CI mới lưu artifact `resolved-cpu-deps-py3.11` và `resolved-cpu-deps-py3.12` từ `pip list --format=freeze` trong 30 ngày. Cần lưu artifact cùng CI run ID và source SHA khi tái lập chính xác. Đây là snapshot theo từng run, không phải lockfile vĩnh viễn.

Mỗi artifact gồm `resolved-cpu-deps.txt` và `resolved-cpu-deps-metadata.json`. Metadata ghi source SHA được kiểm thử, run ID/attempt, URL của run, repository, phiên bản Python và nền tảng; chỉ thu thập các trường không nhạy cảm được liệt kê này. Tải cả hai file trước khi hết hạn 30 ngày và lưu cùng nhau trong hồ sơ nghiệm thu. Kiểm tra riêng kết luận của run: có snapshot dependency chưa chứng minh các test đã đạt. Khi tái lập vẫn cần đúng revision source và các phiên bản hệ điều hành/PostgreSQL tương thích.
