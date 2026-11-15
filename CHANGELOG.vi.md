# Lịch sử thay đổi

> 🌐 Language / Ngôn ngữ: [English](CHANGELOG.md) | **Tiếng Việt**

## v1.0.0 — Multi-Model LLM Text AI Inference (22/11/2026)

- CPU gateway FastAPI tự triển khai; mặc định mock giả lập trên SQLite, không bật GPU.
- Một PostgreSQL dùng chung cho job bất đồng bộ bền vững, xác thực/phân quyền client, idempotency, fencing và truy xuất job chưa rõ kết quả.
- Không áp quota inference nhân tạo cho request đã xác thực; vẫn duy trì bảo vệ trước auth, khóa token sai và giới hạn vật lý/nhà cung cấp.
- Bốn cấu hình GPU E2E L40S riêng tư chính: Qwen3.8-Flash-Next UD-IQ4_XS, Ornith-1.5-35B-A3B Q6_K, Nanbeige4.3-33B Q6_K và Muse-Glimmer-30B Q8_0.
- Hai biến thể Ornith/Nanbeige Q8_0 tùy chọn cũng PASS GPU E2E; Q6_K vẫn là mặc định.
- README EN/VI, tài liệu triển khai/bảo mật, notebook so sánh GPU, thông báo license model, MIT mã nguồn và CI CPU/PostgreSQL.

**Phạm vi:** GPU E2E PASS là bằng chứng một request riêng tư hoàn thành với `mock=false`; không phải chứng nhận chất lượng, throughput tải, chi phí vận hành hoặc SaaS multi-tenant production. Không cung cấp dịch vụ GPU công khai. Xem [ma trận nghiệm thu](docs/QUALIFICATION_MATRIX.vi.md), [chính sách hiện hành](docs/USAGE_POLICY.vi.md) và [GitHub Release](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0).
