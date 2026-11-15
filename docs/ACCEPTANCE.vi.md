# Tiêu chí nghiệm thu CPU Gateway — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](ACCEPTANCE.md) | **Tiếng Việt**


**Offline:**  chạy `PYTHONPATH=src pytest -q`, `python -m compileall -q src scripts tests modal_app.py`, `python scripts/check_structure.py`; thử dry-run công cụ rotation/cấp Secret với fixture riêng tư quyền `0600`. GET public health/catalog không cần token, kiểm tra phân quyền owner/client, khóa sau ba lần nhập sai, giới hạn trước xác thực, validation input, audit không lộ dữ liệu và allowlist model config.

**Notebook GPU API.** Notebook gửi job suy luận thật đến gateway GPU riêng đã cấu hình khi bật chế độ live. CI dùng phản hồi HTTP mô phỏng và chặn socket để kiểm tra luồng gửi, truy xuất và xác thực kết quả.

**Database:** với PostgreSQL 15+ cấu hình riêng, cài `.[postgres,dev]`, sao lưu database đang dùng, cấu hình LLM_TEXT_MIGRATION_DATABASE_URL riêng tư theo [Triển khai](DEPLOYMENT.vi.md), rồi chạy `python -m alembic -c db/alembic.ini upgrade head`, `python -m alembic -c db/alembic.ini current --check-heads`, đặt `LLM_TEXT_TEST_POSTGRESQL_URL` rồi chạy integration tests. Revision kỳ vọng là `20261117_0002`; nâng cấp từ `20261116_0001` bổ sung hai index và không xóa dòng. Xác minh schema guard từ chối thiếu index/unique constraint hoặc revision cũ. Kiểm thử idempotency đa process, model pending capacity, operator recovery fencing, quota windows và dọn dữ liệu dry-run/apply. Kết quả SQLite local không thay thế PostgreSQL thật.

**Vận hành:** xem trước `snapshot`, `reconcile`, `purge` và `purge-windows` không có `--apply`; chỉ quota window hết hạn mới đủ điều kiện xóa theo lô, không xóa bucket đang hoạt động. `recover-queued` cần đúng run ID đủ cũ, chưa claim; không phát lại run có kết quả không rõ và không gọi provider. Xác minh claim token fencing và replay idempotency không tự dispatch. Entrypoint production phải từ chối SQLite/sai revision, quickstart local vẫn được phép dùng SQLite. Source cấu hình giới hạn một gateway process/container, **không** cung cấp distributed rate limiter; cần nghiệm thu ingress/autoscaler chỉ đọc trên deployment thực tế nếu có. Migration/Secrets/deployment phải đối chiếu đúng workspace, URL riêng tư và ngân sách. `verify_cpu_gateway.py` chỉ dùng **GET-only**, không redirect/GPU.

**Nghiệm thu CPU từ xa (độc lập với CI):** Một job synthetic được chấp nhận HTTP 202 và hoàn tất qua worker CPU Modal thực với call ID khớp và được lưu bền vững. Replay cùng request trả HTTP 200, không gọi thêm worker; replay khác nội dung trả HTTP 409. Gateway trở về `mock`, không chạy GPU. Một job không chứng minh khả năng vận hành production nhiều replica.

**Phạm vi:** Các bước trên nghiệm thu CPU. Xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) để xem kết quả triển khai GPU riêng. Chất lượng, tải nhiều replica production, chi phí USD thực tế và phát hành có tiêu chí và bằng chứng riêng.
