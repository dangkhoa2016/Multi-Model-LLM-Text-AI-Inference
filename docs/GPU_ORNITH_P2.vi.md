# GPU P2 — tích hợp Ornith vào gateway riêng tư

> 🌐 Language / Ngôn ngữ: [English](GPU_ORNITH_P2.md) | **Tiếng Việt**

**Biên bản nghiệm thu P2 lịch sử:** Các quy tắc năm lượt/ngày và một job đang chờ ghi bên dưới thuộc chính sách nghiệm thu *cũ* ngày 17/11/2026, không phải mã nguồn hiện tại. Gateway hiện không áp quota job/run/GPU theo ngày hay số lượng đang chờ. Xem [Chính sách sử dụng inference](USAGE_POLICY.vi.md). Các snapshot đã deploy vẫn giữ mã cũ tới khi deploy lại.

## Phạm vi và bằng chứng

Mã nguồn hỗ trợ **triển khai GPU riêng tư**. Người vận hành cần chủ động bật mode GPU và nghiệm thu riêng trước khi chạy production. GPU P1 đã nghiệm thu riêng inference thật của
Ornith-1.5-35B-A3B Q6_K trên Modal L40S. P2 chỉ bổ sung tích hợp gateway
**tắt theo mặc định** cho duy nhất model này.

- GPU app: `modal_gpu_ornith_p2.py` (không tạo HTTP endpoint).
- Đặt `LLM_TEXT_GPU_WORKER_ENVIRONMENT` bằng tên môi trường Modal chứa worker Ornith.
- Volume: `multi-model-llm-text-ornith-q6k-p1-weights`.
- HF revision: `12393612fd4f730ff5aadc23e9b8f9648aa49ceb`.
- SHA-256 của Q6_K: `15d4658bbfc9c6034621729c15bbb50662c82b32a7ddd9624a1e545a74bdbb4b`.
- Image: `ghcr.io/ggml-org/llama.cpp@sha256:ae96e52f8b2106ea82bad786ee2d08bb9b0a8c93403df9c27ae1bf065a118089` (OCI index digest bất biến, đã kiểm tra registry cho `linux/amd64`; chưa nghiệm thu runtime P2).

## Ranh giới request và thực thi

1. FastAPI xác thực client, nhận request general-chat ngắn cho Ornith.
2. PostgreSQL chỉ lưu fingerprint, message digest, quota và claim token
   duy nhất, **không lưu prompt đầu vào nguyên bản**.
3. Gateway gửi claim và payload tạm thời tới private Modal function.
   Nếu không chắc provider nhận call hay chưa, không tự spawn lại.
4. Worker kiểm fingerprint, model và token với PostgreSQL trước khi chuyển
   sang `running`. Claim giả hoặc phát lại không được load GPU.
5. llama.cpp chỉ lắng nghe **localhost** trong container; context 2048,
   tối đa 160 output tokens và một GPU worker đồng thời.
6. Worker lưu phản hồi, token usage và VRAM quan sát được với
   `mock=false`; không ghi prompt vào log.

**Giới hạn riêng tư:** Modal có thể lưu input của function theo chính sách
nền tảng. Văn bản đầu ra được lưu trong PostgreSQL nhưng chưa có cơ chế
mã hóa hoặc tự động retention ở tầng ứng dụng. **Chỉ dùng dữ liệu giả lập**.
Không gửi credential, giao dịch thật, prompt khách hàng hoặc thông tin
tài chính cá nhân. Model có thể lặp lại thông tin được cung cấp.

## Bật mode GPU riêng tư

Gateway mặc định vẫn CPU mock. Chỉ bật GPU khi đặt đủ:
`LLM_TEXT_MODE=modal-gpu-ornith`,
`LLM_TEXT_GPU_ORNITH_ENABLED=1`,
`LLM_TEXT_MAX_OUTSTANDING_JOBS_PER_CLIENT=1`,
`LLM_TEXT_MAX_PENDING_RUNS_PER_MODEL=1`,
`LLM_TEXT_MAX_JOBS_PER_DAY_PER_CLIENT=5` và
`LLM_TEXT_MAX_MODEL_RUNS_PER_DAY_PER_CLIENT=5`.

GPU riêng cần **PostgreSQL Secret riêng**, database test đã migrate
và credential hạn chế quyền. Không sao chép database URL production,
không dùng chung public ingress của CPU gateway. Phải xác minh đủ các
điều kiện trước khi deploy. Giữ nguyên `modal_app.py` và hạ tầng hiện có.

## Chẩn đoán theo giai đoạn, không làm lộ dữ liệu

GPU worker chỉ lưu **mã giai đoạn cố định trong danh sách cho phép** vào
`runs.error_code`. Mã cho biết bước gặp lỗi, **không khẳng định nguyên nhân gốc**:

- `GPU_STAGE_PAYLOAD_INVALID`, `GPU_STAGE_WEIGHTS_VERIFY`,
  `GPU_STAGE_SERVER_BINARY`, `GPU_STAGE_SERVER_START`,
  `GPU_STAGE_SERVER_READY`, `GPU_STAGE_INFERENCE_HTTP`,
  `GPU_STAGE_RESPONSE_PARSE`, `GPU_STAGE_GPU_METRICS`,
  `GPU_STAGE_RESULT_INVALID`, `GPU_STAGE_RESULT_PERSIST`.
- Mã chi tiết của response parser: `GPU_STAGE_RESPONSE_OVERSIZE`,
  `GPU_STAGE_RESPONSE_JSON_INVALID`, `GPU_STAGE_RESPONSE_CHOICES_INVALID`,
  `GPU_STAGE_RESPONSE_CONTENT_EMPTY`, `GPU_STAGE_RESPONSE_CONTENT_INVALID`,
  `GPU_STAGE_RESPONSE_USAGE_INVALID`. Mã `GPU_STAGE_RESPONSE_PARSE`
  vẫn là dự phòng cho lỗi parser chưa phân loại.
- Chẩn đoán nội dung rỗng còn phân biệt **NULL** và **BLANK**,
  finish reason **LENGTH**, **STOP** hoặc **OTHER**, cùng trạng thái có/không
  có trường `reasoning_content` là chuỗi không rỗng. Có 12 mã cố định, ví dụ
  `GPU_STAGE_RESPONSE_EMPTY_NULL_LENGTH_REASONING`. Chỉ sử dụng các danh mục
  cho phép; không lưu nội dung suy luận, response thô, prompt hay finish reason
  ngoài danh mục. Mã `GPU_STAGE_RESPONSE_CONTENT_EMPTY` cũ vẫn được giữ.
- Lỗi khác chưa xác định dùng `GPU_EXECUTION_OUTCOME_UNKNOWN`.

Ứng dụng **không lưu** exception message, stack trace, prompt, HTTP response
body của provider hoặc stdout/stderr của llama.cpp. Mã giai đoạn không chứng
minh lỗi do CUDA, driver hay model. Vẫn giữ `execution_uncertain`, tuyệt đối
không tự động phát lại; chỉ dùng request mới khi đã được cho phép.

Hai request GPU P2 synthetic trên hai database độc lập đều trả `False`
và giữ trạng thái `execution_uncertain`: request đầu có mã
`GPU_EXECUTION_OUTCOME_UNKNOWN`, request thứ hai có mã
`GPU_STAGE_RESPONSE_PARSE`. Các mã parser chi tiết mới **chỉ được kiểm
thử bằng CPU**, không thể dùng để suy ngược nguyên nhân chính xác của hai
request trước. Không phát lại bất kỳ request nào. Giả thuyết giới hạn
output tokens quá nhỏ khiến `message.content` rỗng **chưa được xác nhận**.

Request synthetic GPU P2 thứ ba đã trả `False`, ghi mã
`GPU_STAGE_RESPONSE_CONTENT_EMPTY` trên database riêng khi giới hạn 24 token.
Đây là bằng chứng parser không nhận được văn bản đầu ra hợp lệ, **chưa xác
nhận** model đã dùng hết token để suy luận. Các mã chi tiết mới chỉ được
kiểm thử bằng CPU cho tới lần chạy GPU riêng tiếp theo.

## Review chính sách GPU P2 (ưu tiên CPU)

**Hợp đồng tokens lịch sử (17/11/2026):** Schema request chung mặc định 512 output tokens, còn
GPU riêng tư chỉ chấp nhận từ 1 đến 160. Request không khai báo
`model_config` bị từ chối HTTP 422, không tự giảm ngầm xuống 160.
Thử nghiệm GPU synthetic đã hoàn tất khi khai báo 160, sinh 67 output tokens;
những request giới hạn 24 token trước chưa sinh văn bản hợp lệ. Khi đó từng khuyến nghị khai báo 160 tokens cho thử nghiệm synthetic tiếp theo; đây không phải trần của gateway hiện tại. Các giá trị
nhỏ hơn vẫn hợp lệ nhưng chưa được nghiệm thu độ tin cậy đầu ra. Đây chưa phải
chính sách tokens cho production nói chung.

**Admission lịch sử (17/11/2026):** Giới hạn một run Ornith đang chờ trên toàn bộ model, một job
chưa kết thúc mỗi client và tối đa năm job/model run mỗi client mỗi ngày.
PostgreSQL locks và fencing bảo vệ request gửi song song, idempotency và
quyền sở hữu job. Run không chắc chắn tiếp tục chiếm slot. Những trần ứng dụng này đã được bỏ trong mã nguồn hiện tại. Các kiểm thử lịch sử
không chứng minh khả năng chạy nhiều GPU inference song song.

**Giới hạn billing (lịch sử):** Chưa xác minh giá USD từ provider và chưa có ngân sách
GPU toàn hệ thống được thực thi. Quota theo client không phải giới hạn tiền
chung cho mọi client. Một model slot giới hạn concurrency, không giới hạn
tổng chi phí mỗi ngày. Cần kiểm tra Modal billing/budget trước khi phục vụ
nhiều client.

### Giới hạn tổng số lượt GPU theo chính sách cũ (PostgreSQL, lịch sử)

GPU P2 trước đây **giữ chỗ một lượt admission** cho mỗi run model mới được chấp
nhận trên **toàn bộ client và gateway process sử dụng chung một PostgreSQL
DB**. Mặc định và mức tối đa của mode GPU là **5 lượt trong mỗi ngày UTC**;
`LLM_TEXT_GPU_GLOBAL_DAILY_RESERVATIONS_LIMIT` nhận 1–5. Giao dịch sẽ khóa
hàng `ClientQuota` nội bộ và tăng `UsageWindow` scope
`gpu_daily_reservations`, cùng transaction kiểm quota từng client, model
capacity và tạo job. Request bị từ chối/rollback không bị tính; gửi lại cùng
idempotency không tính lần hai. Request đã được chấp nhận vẫn tính lượt nếu
Modal dispatch thất bại vì không biết provider có thực sự chạy hay chưa.
Không hoàn quota hoặc replay run chưa chắc chắn.

Endpoint owner-only `GET /v1/ops/metrics` báo used/limit/remaining, với ý
nghĩa **số lượt đã giữ chỗ**, không phải số GPU call đã tính tiền. Giới hạn
này chỉ hiệu lực với các process sử dụng **cùng DB**; những database triển khai riêng
khác, app khác và lời gọi Modal nằm ngoài gateway không thuộc phạm vi.
Đây không phải giới hạn chi tiêu USD.

### Đối soát billing Modal (read-only, không phải hard cap USD)

Đọc số chi phí metered theo environment/tháng do chính Modal trả về:

```bash
python scripts/operations/gpu_billing_audit.py \
  --environment "$LLM_TEXT_GPU_WORKER_ENVIRONMENT" \
  --month 2026-11
```

Có thể thêm `--warn-usd <ngưỡng>` để nhận cảnh báo cùng exit code 3 nếu
chi phí metered của environment trong tháng đạt ngưỡng. Script không khởi
động GPU, không thay đổi billing, không chặn chi phí và không xác nhận hóa
đơn cuối kỳ. Số liệu environment có thể bao gồm nhiều app, CPU, RAM, lưu
trữ nên **không thể quy hết cho một request**. Nếu không lấy được dữ liệu
provider, trả kết quả unavailable và exit 2, không báo sai thành $0.

Nên kiểm tra và cấu hình **Workspace Budget** trong Usage and Billing của
Modal. Với gói Team/Enterprise, có thêm **Environment Budget** ở Environments.
Cần xác minh quyền thiết lập và hành vi giới hạn theo gói đang dùng; không
coi cảnh báo là cơ chế bảo đảm tuyệt đối không vượt tiền. Tham khảo tài liệu
[CLI billing](https://modal.com/docs/cli/latest/billing),
[CLI environment](https://modal.com/docs/cli/latest/environment),
và [Modal Environment Budgets](https://modal.com/changelog/workspaces-can-now-set-environment-budgets).

## Các bước nghiệm thu còn lại

Chạy `PYTHONPATH=src python -m pytest -q tests/test_gpu_stage.py`,
toàn bộ suite CPU, lint, kiểm schema và PostgreSQL live trên database
test riêng. Sau đó kiểm một request giả lập end-to-end, phân quyền
client, claim concurrency, idempotency, quota, kết quả không chắc chắn,
tắt GPU và billing. Retry GPU bị từ chối vì payload gốc không được
lưu; client phải chủ động tạo request mới đã xác thực.

**Trạng thái nghiệm thu lịch sử (17/11/2026):** Một request synthetic GPU P2 giới hạn 160 tokens đã hoàn tất và lưu kết quả/metrics bền vững. Các run chưa chắc chắn trước vẫn được giữ nguyên. Admission gateway đã có CPU tests; billing, GPU concurrency và production chưa nghiệm thu đầy đủ.
