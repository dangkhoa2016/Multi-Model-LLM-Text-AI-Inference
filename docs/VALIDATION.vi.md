# Kiểm chứng và tái lập kết quả

> 🌐 Language / Ngôn ngữ: [English](VALIDATION.md) | **Tiếng Việt**

## Revision mã nguồn

Kết quả kiểm thử chỉ áp dụng cho revision và cấu hình thực sự được kiểm tra.

Dùng `git rev-parse HEAD` để xác định checkout và `git rev-parse v1.0.0^{commit}` để xác định revision phát hành. Badge phiên bản là giá trị tĩnh; CI kiểm tra giá trị khớp với `VERSION` và `pyproject.toml`.

[Mã nguồn và ghi chú phát hành v1.0.0](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0).

## Kiểm thử tự động

[Cấu hình CircleCI](../.circleci/config.yml) định nghĩa workflow `cpu-validation`, gồm Python 3.11/3.12, kiểm thử tích hợp PostgreSQL riêng biệt và CPU quickstart từ môi trường sạch. [GitHub Actions](../.github/workflows/ci.yml) hỗ trợ kiểm thử thủ công. Đối chiếu kết quả với SHA đã kiểm thử; kết quả lịch sử không chứng nhận revision khác.

### Xác minh CI theo revision

Kiểm tra workflow CircleCI của commit đang sử dụng. Đối chiếu SHA của workflow với checkout hoặc tag và xem trạng thái cùng artifact của các job.

Để kiểm tra cục bộ, xem [tái lập kiểm thử](#tái-lập-kết-quả) và [tiêu chí nghiệm thu](#tiêu-chí-kiểm-tra-cpu).

## Đánh giá GPU

[So sánh thực nghiệm 16 job](BENCHMARK.vi.md#kết-quả-so-sánh-bốn-model) ghi một phép đo L40S lịch sử, tách biệt. Một lượt production riêng hoàn thành 36/36 job (16 một lượt và 20 hội thoại nhiều lượt), định danh runtime báo cáo khớp và kết thúc tự nhiên. Xem [CSV thực nghiệm](data/gpu-comparison-36jobs.csv). Phần dưới mô tả các kiểm tra chức năng GPU độc lập. Một lượt đo lịch sử riêng biệt hoàn thành 36/36 job, 21.907 token; xem [CSV lịch sử](data/gpu-comparison-fresh-36jobs.csv) và phương pháp trong hướng dẫn benchmark.

Lượt so sánh live trên Kaggle ngày 13/12/2026 với NVIDIA L40S hoàn thành 36/36 job (16 job một lượt và 20 lượt hội thoại trên bốn model), tổng 21.700 token (5.405 đầu vào và 16.295 đầu ra) trong 20 phút 17 giây. Tất cả là yêu cầu mới, kết thúc tự nhiên và định danh runtime báo cáo khớp. Coverage telemetry trong phạm vi áp dụng: core 270/270, extended 585/585.

Các phép đo GPU phản ánh revision mô hình, định dạng lượng tử hóa, inference backend và phần cứng đã thử nghiệm. Kiểm thử tự động của phiên bản phát hành được báo cáo riêng qua CircleCI; xem phương pháp benchmark để biết phạm vi của các kết quả GPU đã ghi nhận.

- [Phương pháp benchmark](BENCHMARK.vi.md): cách diễn giải latency, tái sử dụng runtime và VRAM lấy mẫu.
- [Kiểm chứng CPU từ xa](#kiểm-chứng-cpu-từ-xa-tùy-chọn): thực thi CPU mock từ xa trong phạm vi cụ thể.

## Tái lập kết quả

Từ checkout sạch dùng Python 3.11/3.12 và cách cài CPU trong [Triển khai](DEPLOYMENT.vi.md). Chạy offline tests, lint và kiểm tra cấu trúc; không cần GPU hay weights. Kiểm thử PostgreSQL đa process yêu cầu database **riêng biệt** PostgreSQL 15 đã chạy Alembic. Ghi commit SHA, phiên bản dependency và CI run.

Ghi ID đề bài, revision model và cấu hình sinh cùng các số đo GPU. Ghi lại phiên bản dependency cùng revision mã nguồn đã kiểm thử, ví dụ bằng `python -m pip list --format=freeze`. Danh sách này phản ánh môi trường đã kiểm thử, không phải lockfile.

- Dùng [notebook template](../notebooks/gpu_api_comparison.ipynb) với gateway có xác thực của chính bạn. Notebook mẫu tải về mặc định chạy xem trước offline, không gọi mạng và chỉ lập kế hoạch tác vụ; xem mục 1 để chọn cấu hình tác vụ. Lượt đo đã ghi nhận trên Kaggle sử dụng chế độ live được chủ động chọn.
- Dùng [kiểm thử tích hợp PostgreSQL](../tests/test_postgresql_live.py) với database kiểm thử riêng biệt.
- Đọc [hướng dẫn triển khai](DEPLOYMENT.vi.md) và [điều khoản model](../MODEL_LICENSE.vi.md) trước khi cấu hình suy luận GPU.

Kết quả GPU đã ghi nhận là bằng chứng chức năng có phạm vi cụ thể, không bảo đảm tổng quát về chất lượng, throughput hoặc tính sẵn sàng.

## Khả năng đã kiểm chứng

| Tính năng | Bằng chứng | Kết quả |
|---|---|---|
| FastAPI CPU, xác thực và schema chặt chẽ | Unit/integration test offline | Đã kiểm tra |
| Job PostgreSQL chung, idempotency và fencing | CI Python 3.11/3.12 với PostgreSQL 15 | [Xác minh CI theo revision](#xác-minh-ci-theo-revision) |
| Inference đã xác thực không có quota do ứng dụng áp đặt | [Chính sách hiện hành](USAGE_POLICY.vi.md) và regression test | Đã kiểm tra |
| CPU mock quickstart an toàn | Lệnh curl trong README và test tự động | Chỉ kết quả giả lập |
| Notebook so sánh GPU | Jupyter kernel và HTTP giả lập | Preview, preflight, hiển thị và xuất CSV giả lập; [36 job production thực nghiệm](BENCHMARK.vi.md) gồm 20 lượt hội thoại |
| Modal CPU mock worker tùy chọn | [Kiểm chứng CPU từ xa](#kiểm-chứng-cpu-từ-xa-tùy-chọn) | Một lượt mock từ xa hoàn thành |
| Inference GPU L40S riêng tư | Bốn cấu hình chuẩn trong danh mục model | Đã kiểm tra sinh văn bản; không đo chất lượng/throughput |
| Chất lượng, throughput tải và chi phí USD thực tế | Cần đánh giá riêng | Chưa nghiệm thu |
| Bảo vệ HTTP phân tán đa gateway và production SLA | Integration test Redis atomic; cần xác minh ingress và autoscaler hosted riêng | Chưa nghiệm thu deployment hosted |

## Kiểm chứng gateway dùng chung

Kiểm thử chức năng gateway đã hoàn tất sinh văn bản qua HTTPS có xác thực trên cả bốn tuyến GPU chuẩn. Mỗi tuyến trả HTTP 200, kết quả lưu bền vững ở trạng thái completed khớp SSE và provider xác nhận hoàn thành. Nanbeige Q8 đạt nghiệm thu provisional streaming; ba tuyến còn lại đạt buffered SSE. Kiểm thử tích hợp riêng của Nanbeige xác minh warm reuse qua ba invocation độc lập và native structured output hợp lệ. Đây là kết quả smoke và integration có phạm vi giới hạn, không phải cam kết tổng quát về chất lượng, chi phí, throughput hoặc SLA production.

## Giới hạn vận hành

Chưa có bằng chứng tổng quát về chất lượng đầu ra, throughput khi có tải, chi phí USD thực tế hoặc SLA production. Rate limit và khóa peer hosted dùng chung Redis; audit và in-flight accounting vẫn theo process, chỉ để quan sát. Chưa triển khai heartbeat lease GPU từ xa, mã hóa kết quả ở tầng ứng dụng hoặc retention tự động. Catalog không xác nhận GPU sẵn sàng. Xem [bảo mật](SECURITY.vi.md) và [vận hành](OPERATIONS.vi.md).

## Tiêu chí kiểm tra CPU

**Offline:**  chạy `PYTHONPATH=src pytest -q`, `python -m compileall -q src scripts tests modal_app.py`, `python scripts/check_structure.py`; thử dry-run công cụ rotation/cấp Secret với fixture riêng tư quyền `0600`. GET public health/catalog không cần token, kiểm tra phân quyền owner/client, khóa sau ba lần nhập sai, giới hạn trước xác thực, validation input, audit không lộ dữ liệu và allowlist model config.

**Notebook GPU API.** Notebook gửi job suy luận thật đến gateway GPU riêng đã cấu hình khi bật chế độ live. CI dùng phản hồi HTTP mô phỏng và chặn socket để kiểm tra luồng gửi, truy xuất và xác thực kết quả.

**Database:** với PostgreSQL 15+ cấu hình riêng, cài `.[postgres,dev]`, sao lưu database đang dùng, cấu hình LLM_TEXT_MIGRATION_DATABASE_URL riêng tư theo [Triển khai](DEPLOYMENT.vi.md), rồi chạy `python -m alembic -c db/alembic.ini upgrade head`, `python -m alembic -c db/alembic.ini current --check-heads`, đặt `LLM_TEXT_TEST_POSTGRESQL_URL` rồi chạy integration tests. Revision kỳ vọng là `20261212_0004`; nâng cấp từ `20261116_0001` bổ sung hai index và các trường định danh route nullable, không xóa dòng hay suy đoán route lịch sử. Xác minh schema guard từ chối thiếu index/unique constraint hoặc revision cũ. Kiểm thử idempotency đa process, model pending capacity, operator recovery fencing, quota windows và dọn dữ liệu dry-run/apply. Kết quả SQLite local không thay thế PostgreSQL thật.

**Vận hành:** xem trước `snapshot`, `reconcile`, `purge` và `purge-windows` không có `--apply`; chỉ quota window hết hạn mới đủ điều kiện xóa theo lô, không xóa bucket đang hoạt động. `recover-queued` cần đúng run ID đủ cũ, chưa claim; không phát lại run có kết quả không rõ và không gọi provider. Xác minh claim token fencing và replay idempotency không tự dispatch. Entrypoint production phải từ chối SQLite/sai revision, quickstart local vẫn được phép dùng SQLite. Với gateway trên Modal, kiểm tra các replica dùng chung Redis namespace để giới hạn yêu cầu công khai và tạm khóa nguồn truy cập. Số liệu HTTP, thống kê yêu cầu đang xử lý và audit vẫn theo từng process. Kiểm tra ingress và autoscaler trên hệ thống đã triển khai, bên cạnh các bài kiểm thử tích hợp Redis và PostgreSQL cục bộ. Xem [bảo mật runtime](SECURITY.vi.md). Migration/Secrets/deployment phải đối chiếu đúng workspace, URL riêng tư và ngân sách. `verify_cpu_gateway.py` chỉ dùng **GET-only**, không redirect/GPU.

## Kiểm chứng CPU từ xa (tùy chọn)

Với worker CPU mock từ xa, xác minh HTTP 202, job hoàn thành với call ID khớp được lưu bền vững, replay cùng payload trả 200 không gọi thêm worker và replay khác payload trả 409. Không dùng kiểm thử này để xác nhận GPU hoặc nhiều replica.

**Phạm vi:** Các bước trên nghiệm thu CPU. Xem phần kiểm chứng gateway dùng chung để biết kết quả GPU riêng. Chất lượng, tải nhiều replica production, chi phí USD thực tế và phát hành có tiêu chí và bằng chứng riêng.

**Notebook GPU:** Xem [phương pháp đo](BENCHMARK.vi.md); cần chạy live để thu kết quả mới.
