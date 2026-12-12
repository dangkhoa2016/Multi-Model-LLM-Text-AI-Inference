# Lịch sử thay đổi

> 🌐 Language / Ngôn ngữ: [English](CHANGELOG.md) | **Tiếng Việt**

## v1.0.0

### Gateway và runtime

- FastAPI tự triển khai với API job bền vững và Chat Completions cho văn bản; CPU mock SQLite mặc định, GPU Modal dùng PostgreSQL chung.
- Xác thực Bearer theo client, idempotency, claim fencing, GET-only recovery và đối soát run stale; không tự replay khi kết quả không chắc chắn.
- Bốn model chuẩn trên L40S: Qwen UD-IQ4_XS (Strata), Ornith, Nanbeige và Muse Q8_0 (llama.cpp). Persistent runtime tái sử dụng engine.
- Nanbeige Q8 hỗ trợ context 16K, provisional SSE và grammar kế hoạch tài chính đã kiểm chứng; các tuyến khác dùng buffered SSE.
- Không áp quota inference cho client đã xác thực; duy trì bảo vệ trước xác thực và giới hạn nhà cung cấp.
- Redis dùng chung cho rate limit request công khai và khóa peer giữa các replica gateway hosted; giới hạn container gateway và từng GPU worker cấu hình khi deploy.
- Cấu hình tài nguyên và tham số runtime linh hoạt, PostgreSQL guard không phụ thuộc nhà cung cấp và định danh GPU quan sát được. Các phép đo GPU được công bố sử dụng NVIDIA L40S.
- Telemetry lifecycle job PostgreSQL và telemetry native của engine khi có; giữ nguyên trạng thái chưa có số đo, không backfill kết quả lịch sử.

### Tài liệu

- Tài liệu song ngữ về API, triển khai, bảo mật, vận hành và giấy phép; mã nguồn MIT, điều khoản model/runtime riêng.

### Kiểm chứng

- [Benchmark L40S](docs/BENCHMARK.vi.md): kết quả live ngày 13/12/2026: 36/36 job, 21.700 token; các lượt đo lịch sử được phân biệt trong tài liệu.
- [Ma trận kiểm chứng](docs/VALIDATION.vi.md) và [hướng dẫn tái lập](docs/VALIDATION.vi.md#tái-lập-kết-quả) mô tả phạm vi kiểm thử CPU/PostgreSQL và GPU. Không suy rộng thành bảo đảm chất lượng, thông lượng, chi phí hoặc SLA production.
