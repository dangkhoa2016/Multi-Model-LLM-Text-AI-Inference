# Kiến trúc — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](ARCHITECTURE.md) | **Tiếng Việt**


Mã nguồn hiện tại triển khai **CPU Gateway, bảo mật và vòng đời job bền vững**. FastAPI phục vụ GET công khai, job có Bearer token và model alias. SQLAlchemy lưu trạng thái/owner/idempotency/prompt SHA/config SHA và kết quả mock trong SQLite local hoặc PostgreSQL đã migrate. **Không lưu raw prompt**. Kết quả mock có nhãn `synthetic` rõ ràng.

Môi trường triển khai riêng đã triển khai một Modal App, CPU Gateway, PostgreSQL và worker mock CPU từ xa tùy chọn. Triển khai riêng dùng worker L40S và volume trọng số tách theo model, với trạng thái job trên PostgreSQL dùng chung. Xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md). Endpoint `/health` kiểm tra gateway CPU. Scheduler production và heartbeat của worker từ xa vẫn chưa được nghiệm thu. Model registry gồm Qwen3.8-Flash-Next, Ornith-1.5-35B-A3B, Nanbeige4.3-33B; Muse-Glimmer-30B chỉ là tùy chọn chưa bật. Alias `finance_assistant` là ví dụ kỹ thuật, không phải lựa chọn mặc định đã benchmark.

Rails chịu trách nhiệm user/workspace authorization, xác minh Tags, ActiveRecord filter, BigDecimal reports và correction semantics. Text API **không** có credentials hay truy cập DB tài chính; OCR là dịch vụ độc lập và dữ liệu OCR chưa xác nhận không trở thành ledger confirmed.
