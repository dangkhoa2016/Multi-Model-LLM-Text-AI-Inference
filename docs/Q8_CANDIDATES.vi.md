# Ornith và Nanbeige Q8_0 — nghiệm thu ứng viên GPU riêng tư

> 🌐 Language / Ngôn ngữ: [English](Q8_CANDIDATES.md) | **Tiếng Việt**

**Trạng thái nghiệm thu (22/11/2026):** Hai checkpoint Q8_0 đã được xác minh toàn bộ SHA-256 trên Modal Volume hiện có. Hai worker Q8 riêng đã hoàn thành inference GPU L40S thật qua FastAPI → PostgreSQL → Modal, với nội dung không rỗng và `mock=false`. Worker Q6_K không thay đổi.

Hai bản Q8 có model ID và GPU mode tùy chọn độc lập. Các model Q6_K vẫn là lựa chọn mặc định cho tới khi có **quyết định thay đổi rõ ràng**; GPU E2E PASS không tự động chuyển mặc định.

| Thuộc tính | Ornith Q8 | Nanbeige Q8 |
| --- | --- | --- |
| Model ID | `ornith_1_5_35b_a3b_q8` | `nanbeige4_3_33b_q8` |
| GPU mode riêng | `modal-gpu-ornith-q8` | `modal-gpu-nanbeige-q8` |
| Repository | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `CVLTAI/Nanbeige4.3-33B-GGUF` |
| Revision | `12393612fd4f730ff5aadc23e9b8f9648aa49ceb` | `27beacab2a230715a74d1817eb6c1c8e785c06a9` |
| Tên tệp | `Ornith-1.5-35B-Q8_0.gguf` | `Nanbeige4.3-33B-q8_0.gguf` |
| Kích thước (byte) | 37802149280 | 35195128544 |
| SHA-256 | `de46c4baf4b4dd85ea438bb0f757f21c38841a353506579979bba114311658c3` | `1f1961698180c0ff68d89d1ba057204538af5f6f4a0ac937c4ea5ec77a4f8472` |
| Giấy phép | MIT | Apache-2.0 |
| Modal app riêng | `multi-model-llm-text-ornith-q8-p2` | `multi-model-llm-text-nanbeige-q8-p2` |
| Volume dùng lại | `multi-model-llm-text-ornith-q6k-p1-weights` | `multi-model-llm-text-nanbeige-q6k-p2-weights` |
| Thư mục Q8 riêng | `/weights/ornith-q8` | `/weights/nanbeige-q8` |
| GPU E2E | **PASS** | **PASS** |

## Bằng chứng tiền kiểm

- Hai tệp Q6_K vẫn tồn tại tại đường dẫn cũ với đúng dung lượng (Ornith: 29.208.731.392 byte; Nanbeige: 27.174.308.576 byte).
- Hai tệp Q8 được tải bằng CPU Modal, kích thước và SHA-256 toàn bộ khớp giá trị đã pin.
- Dùng lại các Environment, Volume và PostgreSQL Secret hiện có. Không tạo database, Volume hoặc Environment mới; hai lần xác minh định danh đều trỏ đến `llm_text_staging`.
- Toàn bộ CPU test: **370 passed, 10 skipped**; Ruff và `git diff --check`: **PASS**. Test runtime mô phỏng bổ sung xác minh câu lệnh localhost `llama-server`, tùy chọn Jinja, phân tích response/metrics, từ chối sai model và chặn sai checksum, không sử dụng GPU.
- Hai worker Q8 đã redeploy tại Environment hiện có, không có HTTP công khai, `min_containers=0`, `retries=0` và claim fencing. Autoscaler đã xác nhận `max_containers=null`, không có override; giới hạn `max_containers=1` cũ đã được loại bỏ.

## Quota và admission trong mã nguồn đã deploy trước đây (lịch sử)

Lần gửi Nanbeige Q8 ngày 22/11/2026 nhận HTTP `429` với lỗi `Quota exceeded: jobs_per_day`, **không tạo job ID và không dispatch GPU**.

Kiểm tra PostgreSQL chỉ đọc sau đó xác nhận quota GPU toàn cục **4/5**, quota `jobs_per_day` của `owner` **5/5**, quota `model_runs_per_day` **5/5**; không có run đang hoạt động hay có kết quả không xác định. Tại thời điểm kiểm tra quota lịch sử đó, hai model Q8 chưa có run nào được tiếp nhận; các run nghiệm thu sau này được ghi ở phần dưới. Không đổi client, xóa bộ đếm hay vượt quota để ép nghiệm thu.

Đây là số liệu quota **lịch sử ngày 22/11/2026**. Mã nguồn hiện tại đã bỏ cơ chế chặn theo quota ngày nên không cần đợi reset UTC. Xem [Chính sách sử dụng inference](USAGE_POLICY.vi.md). Gateway CPU và hai worker Q8 đã được redeploy ngày 22/11/2026 theo mã nguồn mới; phiên bản đang chạy không còn áp quota admission cũ. Image CPU gateway đã cài đầy đủ Modal SDK và các dependency để thực hiện dispatch riêng tư.

## Bằng chứng GPU E2E đã nghiệm thu (22/11/2026)

Cả hai model đã hoàn thành một yêu cầu inference GPU L40S thực tế qua FastAPI → PostgreSQL dùng chung `llm_text_staging` → Modal riêng tư. Bản ghi PostgreSQL xác nhận `completed`, `mock=false`, nội dung không rỗng và không có mã lỗi.

| Chỉ số | Ornith Q8_0 | Nanbeige Q8_0 |
| --- | ---: | ---: |
| GPU E2E | **PASS** | **PASS** |
| Job ID | `bd55f422-564b-4221-8d2f-83d5cc17763e` | `3483600d-f4e4-4749-9eac-9b436819a202` |
| Run ID | `787908cc-d963-4c18-bc71-57c98a7571b0` | `aaa2a198-dc3f-43ac-8be9-7acc096fad92` |
| Input / output tokens | 15 / 34 | 45 / 2 |
| Thời gian worker (giây) | 10,692 | 38,428 |
| VRAM quan sát (MiB) | 40.460 | 43.606 |

Request Ornith đầu tiên `8553e555-3e22-4f8f-b4d3-7d5bd303b744` vẫn ở trạng thái `queued` (`CPU_DISPATCH_NOT_CLAIMED`) vì image CPU gateway thiếu dependency `grpclib` của Modal SDK. Sau khi thêm `modal==1.6.4` vào image và redeploy gateway hiện có, một request Ornith **mới** đã hoàn thành thành công.

Run Nanbeige Q8 đầu tiên (`4a728e39-83ad-4e75-94ca-83fe777b1e44`) vẫn giữ trạng thái `execution_uncertain` với `GPU_STAGE_SERVER_READY`. Bài chẩn đoán GPU độc lập, không gửi prompt, phát hiện lỗi cấp phát bộ nhớ CUDA/context khi số lớp GPU cố định. Sử dụng `--n-gpu-layers auto --fit on` giúp llama-server khởi động thành công mà không áp trần context cố định. Sau khi cập nhật **chỉ adapter Nanbeige Q8** và redeploy worker cũ, request Nanbeige **mới** đã hoàn thành. Không replay, xóa hay tự ý thay đổi trạng thái các run cũ.

Thời gian worker không bao gồm toàn bộ độ trễ từ gateway tới kết quả; VRAM quan sát không phải VRAM đỉnh. Đây là bằng chứng nghiệm thu một yêu cầu cho mỗi model, **không phải benchmark chất lượng hay thông lượng**. Hai bản Q8 tiếp tục là lựa chọn tùy chọn; model ID, weights và chế độ mặc định Q6_K được giữ nguyên. GitHub Release v1.0.0 đã được xuất bản. Việc chuyển Q8_0 thành mặc định vẫn cần quyết định riêng, rõ ràng.
