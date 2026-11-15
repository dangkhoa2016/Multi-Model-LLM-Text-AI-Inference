# Tiêu chí nghiệm thu CPU Gateway — Tiếng Việt

[English](ACCEPTANCE.md)

**Offline:** chạy `PYTHONPATH=src pytest -q`, `python -m compileall -q src scripts tests modal_app.py`, `python scripts/check_structure.py`; thử dry-run công cụ rotation/cấp Secret với fixture riêng tư quyền `0600`. GET public health/catalog không cần token, kiểm tra phân quyền owner/client, khóa sau ba lần nhập sai, giới hạn trước xác thực, validation input, audit không lộ dữ liệu và allowlist model config.

**Database:** trên PostgreSQL 15+ cấu hình riêng, cài `.[postgres,dev]`, chạy `alembic upgrade head`, `alembic current --check-heads`, đặt `LLM_TEXT_TEST_POSTGRESQL_URL` và chạy integration tests. Hai process gửi cùng request/key chỉ được tạo **một** job; cần kiểm tra quota client/model/day/poll đồng thời và phân loại stale runs. Kết quả SQLite local không thay cho nghiệm thu PostgreSQL thật.

**Vận hành:** chạy `snapshot`, `reconcile`, `purge` không có `--apply` trước; đảm bảo uncertain job không được retry/purge, claim token cũ không thể hoàn tất. Migration/Secrets/deployment phải xác minh đúng workspace, URL riêng tư và ngân sách. `verify_cpu_gateway.py` chỉ gọi **GET-only**, không redirect/GPU.

**Ngoài phạm vi:** deploy Modal, tải GGUF, chạy GPU inference, đo token/VRAM, bảo đảm hóa đơn và tạo release. Những việc này cần phê duyệt cùng bằng chứng nghiệm thu riêng; catalog chỉ đánh dấu model đã cấu hình, không phải đã xác minh hoạt động.
