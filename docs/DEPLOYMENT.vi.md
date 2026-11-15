# Triển khai — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](DEPLOYMENT.md) | **Tiếng Việt**


## CPU offline (an toàn)

Python 3.11+; không cần GPU hay tài khoản Modal.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
export LLM_TEXT_MODE=mock
export LLM_TEXT_DATABASE_URL='sqlite:///./llm_text_local.sqlite3'
export LLM_TEXT_OWNER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
llm-text-gateway
# Terminal khác: curl http://127.0.0.1:8000/health
```

Không commit/token, không chụp transcript có token, không expose ra Internet. SQLite chỉ dùng một process. PostgreSQL 15+ cần cài `.[postgres]` và chạy Alembic với URL writer riêng tư như hướng dẫn bên dưới; cần sao lưu trước khi migration. Gateway từ chối schema có phiên bản không khớp.

### Ranh giới database production

**ASGI factory dành cho môi trường hosted** `multi_model_llm_text_ai_inference.api:production_app` bắt buộc có `LLM_TEXT_DATABASE_URL` **được thiết lập rõ ràng**, dùng driver `postgresql+psycopg` và có tên database. Nếu biến bị thiếu, rỗng, sai định dạng, trỏ tới SQLite, dialect khác hoặc driver PostgreSQL khác, ứng dụng **từ chối trước khi mở kết nối** và không in credential trong thông báo lỗi. PostgreSQL cũng phải có Alembic revision hợp lệ; nếu không, ứng dụng không khởi động.

Ngược lại, lệnh `llm-text-gateway` chỉ nghe localhost và chủ động dùng `api:create_api`, vì vậy **SQLite vẫn hỗ trợ quickstart local/test**. Không công khai entrypoint development này trên Internet. Cả CPU gateway và CPU mock worker trên Modal đều kiểm tra URL PostgreSQL production; riêng guard này không đủ chứng minh deployment hoặc cấu hình mạng/TLS của nhà cung cấp; nghiệm thu triển khai là bằng chứng độc lập.

### Nâng cấp schema PostgreSQL và dọn các cửa sổ quota

Trước khi khởi động lại CPU gateway, **sao lưu PostgreSQL** và nâng cấp Alembic từ revision `20261116_0001` lên `20261117_0002` bằng tài khoản migration-writer được cấp quyền:

Đặt URL writer trong môi trường shell riêng tư **trước** khi chạy Alembic. Đây là tài khoản migration, không phải credential của CPU Gateway và không được commit:

```bash
export LLM_TEXT_MIGRATION_DATABASE_URL='postgresql+psycopg://MIGRATION_WRITER:YOUR_PRIVATE_PASSWORD@DB_HOST:5432/DB_NAME'
PYTHONPATH=src python -m alembic -c db/alembic.ini upgrade head
PYTHONPATH=src python -m alembic -c db/alembic.ini current --check-heads
```

Revision `20261117_0002` tạo `ix_runs_model_status` để đếm pending capacity theo model và `ix_usage_windows_bucket_start` để dọn quota theo lô. **Migration không xóa dữ liệu.** Kiểm tra schema khởi động yêu cầu đủ index và các unique constraint đã đặt tên; database dùng revision cũ hoặc migration thiếu bước phải từ chối khởi động. Việc tạo index trên bảng lớn có thể giữ lock PostgreSQL, vì vậy cần chọn thời điểm maintenance được phê duyệt.

Dọn quota là thao tác **thủ công chỉ dành cho người vận hành** trên PostgreSQL được cấu hình rõ ràng; ứng dụng không tự chạy định kỳ hay tự xóa khi khởi động:

```bash
export LLM_TEXT_DATABASE_URL='postgresql+psycopg://USER:PRIVATE_PASSWORD@HOST:5432/DATABASE'
PYTHONPATH=src python scripts/operations/jobs.py purge-windows \
  --window-retention-days 7 --batch-limit 1000
# Kiểm tra eligible_expired_quota_windows rồi mới chủ động phê duyệt:
PYTHONPATH=src python scripts/operations/jobs.py purge-windows \
  --window-retention-days 7 --batch-limit 1000 --apply
```

Mặc định là dry-run. `--apply` xóa tối đa một lô bucket có **thời điểm bắt đầu** cũ hơn ngưỡng retention, không chạm đến bucket đang hoạt động. Thời gian giữ lại phải từ 2–3650 ngày; mỗi lô 1–10000 dòng. Chỉ chạy lô tiếp theo sau khi kiểm tra số dòng và tải database. Chức năng chỉ xóa bộ đếm quota quá cũ, không xóa job, model hoặc security audit. Không chạy GPU/Modal.

## Triển khai CPU trên Modal

`modal_app.py` khai báo CPU gateway và CPU mock worker tùy chọn, không gắn model weights. Luồng CPU từ xa đã được nghiệm thu riêng. Chế độ mặc định là `mock`. Sáu cấu hình worker GPU riêng tư gồm Qwen, Ornith Q6_K, Nanbeige Q6_K, Muse Q8_0, Ornith Q8_0 và Nanbeige Q8_0. Các file tương ứng: `modal_gpu_qwen_p2.py`, `modal_gpu_ornith_p2.py`, `modal_gpu_nanbeige_p2.py`, `modal_gpu_muse_p2.py`, `modal_gpu_ornith_q8_p2.py` và `modal_gpu_nanbeige_q8_p2.py`. Cả sáu đã PASS E2E L40S trước hoặc trong ngày 22/11/2026. Điều này không có nghĩa đã triển khai production hay mở HTTP GPU công khai. Trước khi deploy cần xác minh workspace, environment, Secret, PostgreSQL hiện có, quyền, ngân sách và autoscaler override. `LLM_TEXT_MODE=mock` không khởi động GPU; `modal-cpu-mock` cần chủ động bật.

## Triển khai GPU riêng

Các GPU mode riêng tư gồm `modal-gpu-qwen`, `modal-gpu-ornith`, `modal-gpu-nanbeige`, `modal-gpu-muse`, `modal-gpu-ornith-q8` và `modal-gpu-nanbeige-q8`. Hai biến thể Q8_0 Ornith/Nanbeige là tùy chọn, Q6_K vẫn mặc định. Đặt `LLM_TEXT_GPU_WORKER_ENVIRONMENT` cho gateway bằng tên môi trường Modal hiện chứa worker tương ứng. Ornith và Nanbeige dùng hai switch opt-in hiện có. Qwen dùng mode tường minh. Không còn trần do ứng dụng đặt ra về job/ngày, model run/ngày, GPU reservation/ngày hoặc số run đang chờ. Tài nguyên phần cứng và chi phí nhà cung cấp vẫn hữu hạn. Xem [chính sách sử dụng inference](USAGE_POLICY.vi.md); cần deploy lại worker/gateway để áp dụng thay đổi trong mã nguồn.

Qwen dùng app `multi-model-llm-text-qwen-strata-p2` và Secret riêng `multi-model-llm-text-qwen-postgresql`. Trước khi triển khai app, kiểm tra Secret trong môi trường Modal do `LLM_TEXT_GPU_WORKER_ENVIRONMENT` của gateway chỉ định. Xác nhận Secret chứa `LLM_TEXT_DATABASE_URL` trỏ đến **cùng PostgreSQL database hiện có** mà gateway và các GPU worker khác sử dụng. Không cần biến `EXPECTED_DATABASE` riêng cho từng model hoặc tạo database mới. Worker từ chối các database được bảo vệ và kiểm tra Alembic schema trước khi inference. Kiểm tra sức khỏe gateway và tra cứu model xác nhận cấu hình. Một request hoàn thành với kết quả thực xác nhận GPU đã xử lý request đó.

Worker L40S dùng 96 GiB RAM host và bốn shard GGUF đã pin. Lượt E2E xác nhận một request qua triển khai riêng. Chất lượng, thông lượng khi có tải và khả năng vận hành production cần bằng chứng riêng. Worker được gọi qua Modal. Người vận hành cần đối chiếu các lượt chạy chưa rõ kết quả trước khi gửi job mới. Dùng mode riêng theo model.

## Ranh giới triển khai một CPU gateway

**Cấu hình trong mã nguồn hiện tại:** lệnh local `llm-text-gateway` chỉ nghe `127.0.0.1`, dùng `workers=1` và `reload=False`. HTTP gateway trên Modal `llm_text_cpu_gateway` khai báo `max_containers=1`; CPU mock job worker là dịch vụ **riêng**, không phải HTTP gateway thứ hai, nên có giới hạn container khác. Bảo vệ truy cập công khai/ẩn danh trước auth, lockout khi thử token sai và bộ đếm HTTP audit chỉ có hiệu lực **trong từng gateway process**. HTTP in-flight chỉ đo lường, không chặn request. PostgreSQL phối hợp idempotency, claim và quyền sở hữu job, không còn áp quota job.

**Bước đối chiếu chỉ đọc, sau khi đã có một deployment được phê duyệt:**

```bash
# Chọn đúng tài khoản/profile và môi trường Modal; không triển khai gì mới.
modal function autoscaler settings \
  Multi-Model-LLM-Text-AI-Inference/llm_text_cpu_gateway \
  --env YOUR_MODAL_ENVIRONMENT --json
```

Xác minh `max_containers` **đang có hiệu lực** là `1`, và kiểm tra có override nào đang hoạt động hay không. Decorator trong mã nguồn **không đảm bảo singleton tại runtime**: Modal cho phép thay đổi autoscaler trực tiếp, và các bản triển khai đang chuyển đổi hoặc phiên bản ứng dụng được expose độc lập có thể cùng hoạt động. Phải xác minh ingress chỉ phục vụ qua một HTTP gateway process, không tự mở thêm worker hoặc gateway service khác. Nếu chưa deploy, ghi **chưa xác minh**, không ghi đạt. Không được cộng số CPU job-worker containers vào số gateway.

**Trước khi mở từ hai HTTP gateway process trở lên**, phải triển khai và kiểm thử pre-auth rate-limit, peer lockout và global in-flight admission dùng chung (ví dụ trusted edge kết hợp Redis/Valkey atomic). Phải từ chối an toàn khi hệ thống giới hạn dùng chung không hoạt động, kiểm chứng danh tính IP qua ingress, và kiểm thử concurrent nhiều process / nhiều phiên bản. Mã nguồn hiện tại **chưa có distributed limits**, dù PostgreSQL job admission đã dùng chung transaction. Phân tích source không thay thế kiểm tra autoscaler có hiệu lực và các deployment revision chồng lấn; một lượt chạy worker CPU từ xa không chứng minh rate limit phân tán.

## Cấu hình bảo mật gateway

Bảo vệ truy cập công khai/ẩn danh CPU-local (không giới hạn inference đã xác thực) có các biến tương thích là `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (mặc định `120`) và `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (mặc định `2000`). Audit ẩn dữ liệu nhạy cảm có thể bật bằng `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` kèm `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (mặc định `120`); cần cấu hình nơi thu thập INFO logs riêng. Xem [.env.example](../.env.example), [Bảo mật](SECURITY.vi.md) và [Xoay vòng token](TOKEN_ROTATION.vi.md). Các giới hạn trong một process chưa đủ khi triển khai nhiều gateway replica công khai mà thiếu edge/Redis limiters.

### Cấu hình tăng cường CPU gateway

Các giá trị sau chỉ có hiệu lực trong CPU gateway process và cần được điều chỉnh sau khi đo hạ tầng PostgreSQL/ingress thực tế; mặc định không phải cam kết production SLA:

| Biến | Mặc định | Tác dụng |
|---|---:|---|
| `LLM_TEXT_TRUSTED_PROXY_CIDRS` | rỗng | Danh sách CIDR của proxy socket được tin cậy; không bật trên Modal khi chưa xác minh ASGI client scope |
| `LLM_TEXT_MAX_INFLIGHT_REQUESTS` | cũ | Giữ tương thích; HTTP in-flight chỉ là metrics, không chặn admission |
| `LLM_TEXT_MAX_INFLIGHT_REQUESTS_PER_PEER` | cũ | Giữ tương thích; không có trần in-flight theo peer |
| `LLM_TEXT_REQUEST_BODY_TIMEOUT_SECONDS` | 30 | Thời gian đọc body tối đa; quá hạn trả HTTP 408 |
| `LLM_TEXT_POSTGRES_POOL_SIZE` | 5 | SQLAlchemy PostgreSQL pool connections mỗi process |
| `LLM_TEXT_POSTGRES_MAX_OVERFLOW` | 5 | Số kết nối PostgreSQL bổ sung mỗi process |
| `LLM_TEXT_POSTGRES_POOL_TIMEOUT_SECONDS` | 5 | Thời gian chờ kết nối pool |
| `LLM_TEXT_POSTGRES_STATEMENT_TIMEOUT_MS` | 30000 | Timeout câu lệnh PostgreSQL tại server |
| `LLM_TEXT_POSTGRES_LOCK_TIMEOUT_MS` | 5000 | Timeout chờ PostgreSQL lock |

Uvicorn local giữ nguyên socket peer nhờ `proxy_headers=False`. Reverse proxy ở bên ngoài **phải** ghi đè hoặc nối thêm `X-Forwarded-For` trước khi có thể bật trusted CIDRs an toàn. Lỗi pool/operational của SQLAlchemy trả HTTP 503/`Retry-After: 2`, không để lộ SQL hoặc token. Khi POST không rõ kết quả, phải phục hồi theo `request_id` gốc trước khi gửi request mới. Dự án **chưa có** shared Redis limits, timeout toàn bộ quá trình xử lý request hoặc GPU concurrency controls. Xem thêm [Bảo mật](SECURITY.vi.md).

Script xoay vòng token chỉ sửa `.env` local riêng tư, **không tự đồng bộ provider Secrets** hoặc tự nạp biến vào gateway. Người quản trị phải dùng đúng cơ chế Secret/deployment để áp dụng.

## Cấp Modal Secrets cho CPU Gateway (tự chọn thực hiện)

`modal_app.py` gắn hai Secret riêng, **đã tồn tại**: `multi-model-llm-text-auth` cho `LLM_TEXT_OWNER_TOKEN`, danh sách hash client tùy chọn và `LLM_TEXT_MODE=mock`; `multi-model-llm-text-postgresql` chỉ chứa `LLM_TEXT_DATABASE_URL`. Gateway không nhận token Hugging Face, credential migration hoặc biến GPU. CPU Gateway Modal và một lượt chạy worker mock từ xa đã được nghiệm thu trong môi trường riêng; đây không phải bước tự động của CI.

Trước khi deploy, sao lưu database và chạy Alembic từ URL writer riêng tư, không đưa URL writer vào Gateway Secret:

```bash
export LLM_TEXT_MIGRATION_DATABASE_URL='postgresql+psycopg://USER:PRIVATE_PASSWORD@HOST:5432/DATABASE'
PYTHONPATH=src python -m alembic -c db/alembic.ini upgrade head
PYTHONPATH=src python -m alembic -c db/alembic.ini current --check-heads
```

Tạo file riêng quyền `0600` chứa `LLM_TEXT_OWNER_TOKEN`, `LLM_TEXT_DATABASE_URL`, tùy chọn `LLM_TEXT_CLIENT_KEY_HASHES_JSON` và `LLM_TEXT_MODE=mock`. Chạy dry-run và chỉ áp dụng khi đã xác minh đúng tài khoản, profile và environment Modal:

```bash
PYTHONPATH=src python scripts/deployment/create_modal_secrets.py --env-file /secure/llm-text-gateway.env
PYTHONPATH=src python scripts/deployment/create_modal_secrets.py \
  --env-file /secure/llm-text-gateway.env \
  --profile YOUR_MODAL_PROFILE --environment YOUR_MODAL_ENVIRONMENT --apply
# Chỉ sau khi đã được phê duyệt triển khai:
PYTHONPATH=src modal deploy modal_app.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
```

Script không ghi đè Secret cũ, không tự deploy, không gọi GPU; nhưng `--apply` thật sự liên lạc Modal và có thể phát sinh chi phí nhà cung cấp. Kiểm tra sau triển khai bằng **GET-only** và file token chủ sở hữu quyền `0600`:

```bash
PYTHONPATH=src python scripts/deployment/verify_cpu_gateway.py \
  --base-url 'https://YOUR_GATEWAY_HOST' \
  --owner-token-file /secure/current-owner-token.txt
```

Không theo redirect khi mang Bearer token, không dùng HTTP bên ngoài localhost và không xem GET health là bằng chứng model/GPU đã sẵn sàng.


### CPU worker Modal tùy chọn

Ứng dụng cũng khai báo hàm CPU-only `llm_text_cpu_mock_job_worker`: chỉ mount database Secret, **không nhận Bearer owner token**; worker nhận `run_id` và `claim_token`, không tải model. Sau khi gateway CPU đã được nghiệm thu, operator có thể chủ động thay `LLM_TEXT_MODE=modal-cpu-mock` qua quy trình update Secret riêng. **Không bật mode này khi tạo Secret lần đầu**; helper provisioning chỉ chấp nhận `mock`. CPU worker trên Modal vẫn có thể phát sinh chi phí nhà cung cấp. Nếu mất xác nhận spawn, gateway giữ `dispatch_uncertain` và không tự spawn lại; cần kiểm tra thủ công.

### Phục hồi một CPU mock run queued chưa được claim

Nếu dispatcher lỗi, job đã được chấp nhận có thể còn `queued`. Không gửi POST mới để xử lý vòng tránh; hãy dùng request ID cũ xác minh job ID và run ID. CLI sau chỉ kết nối tới **PostgreSQL được cấp quyền**; chỉ khi thêm `--apply` mới thực thi một CPU mock run được chỉ định. Lệnh **không** gọi Modal hoặc GPU:

```bash
export LLM_TEXT_DATABASE_URL='postgresql+psycopg://USER:PRIVATE_PASSWORD@HOST:5432/DATABASE'
PYTHONPATH=src python scripts/operations/jobs.py recover-queued \
  --job-id JOB_UUID --run-id RUN_UUID
# Kiểm tra eligible=true và applied=false; tự xác minh chưa phát sinh provider call.
PYTHONPATH=src python scripts/operations/jobs.py recover-queued \
  --job-id JOB_UUID --run-id RUN_UUID --apply
```

Mặc định chỉ cho phép sau 300 giây kể từ lần cập nhật cuối của job cha (có thể cấu hình `--queued-age-seconds`, tối thiểu 60 giây). Claim có điều kiện chỉ chấp nhận run `queued` với **toàn bộ dấu vết dispatch/thực thi đều chưa tồn tại**, do đó hai người vận hành không thể cùng claim run. Lệnh chỉ in kết quả boolean; `applied=true` nghĩa là đã claim chứ không chứng minh dịch vụ bên ngoài nhận việc. Quy trình này **chỉ dành cho CPU mock**, không áp dụng với run có kết quả không rõ hoặc provider inference thực. Luôn xem trước và đối chiếu ID trước khi apply.
