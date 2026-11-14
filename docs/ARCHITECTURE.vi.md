# Kiến trúc — Tiếng Việt

[English](ARCHITECTURE.md)

Gói hiện tại triển khai **nền tảng A và một phần bảo mật/durable jobs CPU thuộc B**. FastAPI phục vụ GET công khai, job có Bearer token và model alias. SQLAlchemy lưu trạng thái/owner/idempotency/prompt SHA/config SHA và kết quả mock trong SQLite local hoặc PostgreSQL đã migrate. **Không lưu raw prompt**. Kết quả mock có nhãn `synthetic` rõ ràng.

Thiết kế tương lai: một Modal App, CPU gateway, PostgreSQL và GPU worker/Volume riêng theo model. Hiện **chưa có scheduler/lease heartbeat/GPU runtime, cũng chưa có revision/checksum được xác thực**. Model registry gồm Qwen3.8-Flash-Next, Ornith-1.5-35B-A3B, Nanbeige4.3-33B; Muse-Glimmer-30B chỉ là tùy chọn chưa bật. Alias `finance_assistant` là ví dụ kỹ thuật, không phải lựa chọn mặc định đã benchmark.

Rails chịu trách nhiệm user/workspace authorization, xác minh Tags, ActiveRecord filter, BigDecimal reports và correction semantics. Text API **không** có credentials hay truy cập DB tài chính; OCR là dịch vụ độc lập và dữ liệu OCR chưa xác nhận không trở thành ledger confirmed.
