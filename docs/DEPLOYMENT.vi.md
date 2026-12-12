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
export LLM_TEXT_API_BEARER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
llm-text-gateway
# Terminal khác: curl http://127.0.0.1:8000/health
```

Không commit/token, không chụp transcript có token, không expose ra Internet. SQLite chỉ dùng một process. PostgreSQL 15+ cần cài `.[postgres]` và chạy Alembic với URL writer riêng tư như hướng dẫn bên dưới; cần sao lưu trước khi migration. Gateway từ chối schema có phiên bản không khớp.

### Ranh giới database production

**ASGI factory dành cho môi trường hosted** `multi_model_llm_text_ai_inference.api:production_app` bắt buộc có `LLM_TEXT_DATABASE_URL` **được thiết lập rõ ràng**, dùng driver `postgresql+psycopg` và có tên database. Nếu biến bị thiếu, rỗng, sai định dạng, trỏ tới SQLite, dialect khác hoặc driver PostgreSQL khác, ứng dụng **từ chối trước khi mở kết nối** và không in credential trong thông báo lỗi. PostgreSQL cũng phải có Alembic revision hợp lệ; nếu không, ứng dụng không khởi động.

Ngược lại, lệnh `llm-text-gateway` chỉ nghe localhost và chủ động dùng `api:create_api`, vì vậy **SQLite vẫn hỗ trợ quickstart local/test**. Không công khai entrypoint development này trên Internet. Cả CPU gateway và CPU mock worker trên Modal đều kiểm tra URL PostgreSQL production; riêng guard này không đủ chứng minh deployment hoặc cấu hình mạng/TLS của nhà cung cấp; nghiệm thu triển khai là bằng chứng độc lập.

### Nâng cấp schema PostgreSQL và dọn các cửa sổ quota

Trước khi khởi động lại gateway hoặc worker, **sao lưu PostgreSQL** và nâng cấp Alembic lên `20261212_0004` bằng tài khoản migration-writer được cấp quyền. Các migration bổ sung giữ nguyên bản ghi cũ. Revision `20261128_0003` lưu execution identity; `20261212_0004` thêm provenance đồng hồ lifecycle nullable. Không backfill timestamp cũ. Không phục hồi hoặc retry run chưa xác định được route. Giải quyết job đang hoạt động trước khi nâng cấp đồng bộ schema/gateway/worker; worker cũ yêu cầu revision schema ban đầu.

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

`modal_app.py` khai báo CPU gateway và worker CPU giả lập tùy chọn, không gắn trọng số. Để suy luận GPU riêng, triển khai bốn entrypoint chuẩn bên dưới. Xác minh workspace, môi trường, Secret, PostgreSQL chung, quyền, ngân sách và autoscaler override. Mode `mock` không khởi động GPU; `modal-cpu-mock` cần chủ động bật.

## Triển khai GPU riêng

### Gateway dùng chung được khuyến nghị

Dùng chế độ chuẩn `LLM_TEXT_MODE=modal` với một URL HTTPS, một token và một PostgreSQL dùng chung. Trường JSON `model` chọn worker riêng cho từng request. Triển khai mới có thể dùng một môi trường Modal; các môi trường riêng hiện có chỉ là tùy chọn, không bắt buộc.

1. Chọn một PostgreSQL có tên (dùng lại database phù hợp), xác minh đúng database, sao lưu rồi nâng cấp đến `20261212_0004` bằng credential migration-writer riêng theo hướng dẫn trên. Không gắn credential migration vào worker runtime.
2. Cài extras Modal/PostgreSQL. Chuẩn bị trọng số đúng revision đã xác minh trong Volume và đường dẫn do từng entrypoint khai báo; xem [danh mục model và artifact](MODEL_CATALOG.vi.md). Cấu hình Qwen đã nghiệm thu dùng RAM host 96 GiB. Dùng lại Volume phù hợp.
3. Cấu hình `multi-model-llm-text-postgresql` với `LLM_TEXT_DATABASE_URL` dùng chung một database; có thể tách tài khoản theo quyền tối thiểu. Cấu hình owner token và digest client tùy chọn trong Secret `multi-model-llm-text-auth` chỉ gắn vào gateway, bảo toàn các key hiện có. Các worker hỗ trợ tên DB Secret hợp lệ do người vận hành chọn qua `LLM_TEXT_DATABASE_SECRET_NAME` khi deploy, mặc định chuẩn là Secret chung.
4. Thêm cấu hình không chứa bí mật sau vào auth Secret gateway:

   ```dotenv
   LLM_TEXT_MODE=modal
   LLM_TEXT_ENABLED_MODELS=qwen3p8_flash_next,ornith_1_5_35b_a3b,nanbeige4_3_33b,muse_glimmer_30b
   LLM_TEXT_GPU_WORKER_ENVIRONMENT=YOUR_MODAL_ENVIRONMENT
   ```

   Chỉ bật ID chính muốn phục vụ. Biến tùy chọn `LLM_TEXT_GPU_WORKER_ENVIRONMENTS_JSON` ánh xạ ID chuẩn đã bật đến tên môi trường hiện có. Bỏ qua nếu dùng một môi trường. Nhiều Secret hoặc tài khoản không có nghĩa nhiều database.

   Có thể truyền các cấu hình không bí mật tương tự trong shell triển khai gateway. Với runtime URL đã xác minh kết nối direct-session, đặt rõ `LLM_TEXT_LIVE_FROM_DATABASE_URL=1` trong cả shell triển khai gateway và Nanbeige; nếu không, dùng `LLM_TEXT_LIVE_POSTGRESQL_DSN` direct-session riêng trong database Secret tương ứng. Không bật tùy chọn này cho transaction pooler.

5. Triển khai các entrypoint worker được chọn từ đúng checkout trước: `modal_gpu_qwen.py`, `modal_gpu_ornith.py`, `modal_gpu_nanbeige.py`, `modal_gpu_muse.py`. Sau đó triển khai `modal_app.py` làm HTTP gateway dùng chung. Chỉ định profile/môi trường rõ ràng theo ví dụ bên dưới cho từng entrypoint và dùng đúng môi trường được cấp quyền. Trước khi triển khai, xác minh ngân sách, quyền, trọng số, tên Secret runtime và autoscaler thực tế. Dùng cùng Redis namespace giữa các revision gateway.
6. Xác minh GET `/health` báo mode `modal`, GET `/v1/models` trả đúng ID đã bật. Đây là kiểm tra cấu hình CPU, không chứng minh GPU sẵn sàng. Kiểm tra chi tiết model có xác thực, cấu hình URL/token chung trong notebook và xem trước. Chỉ bật live khi đã duyệt ngân sách. Giữ request ID để truy xuất chỉ qua GET nếu chưa rõ kết quả.

Mã nguồn mặc định vẫn là `mock`.

### Chuẩn bị trọng số và triển khai từ một checkout

Các lệnh và bảng dưới đây dành cho người tự triển khai, không chạy trong CI. Dùng Python 3.11+, một môi trường Modal do bạn chọn, PostgreSQL đã migrate và các Secret ở bước trên. Cài extras tại thư mục gốc:

```bash
python -m pip install -e '.[postgres,modal]'
```

| Mô hình | Volume (tên chính xác) | Đường dẫn trong worker |
|---|---|---|
| Qwen | `multi-model-llm-text-qwen-weights` | `/weights/f5d175de2cf7f720d45d6064019a81fcf056e986/UD-IQ4_XS/` |
| Ornith | `multi-model-llm-text-ornith-weights` | `/weights/ornith-q8/Ornith-1.5-35B-Q8_0.gguf` |
| Nanbeige | `multi-model-llm-text-nanbeige-weights` | `/weights/nanbeige-q8/Nanbeige4.3-33B-q8_0.gguf` |
| Muse | `multi-model-llm-text-muse-weights` | `/weights/muse/Muse-Glimmer-30B-Q8_0.gguf` |

Tải đúng repository, revision và filename theo danh mục model; kiểm tra kích thước byte và SHA-256 toàn file trước khi tải vào Volume. Các profile [Ornith](../models/ornith_q8.preflight.json), [Nanbeige](../models/nanbeige_q8.preflight.json), [Muse](../models/muse_glimmer_q8.preflight.json) chứa các giá trị tham chiếu. Qwen cần bốn shard và verified-manifest.json đúng repo, revision, danh sách shards theo thứ tự với name, bytes, sha256; đối chiếu hằng số SHARDS trong [Strata adapter](../src/multi_model_llm_text_ai_inference/engines/strata_qwen.py). Chỉ ghi manifest sau khi tự xác minh toàn bộ file; worker kiểm tra manifest và kích thước, không thay thế bước hash. Tạo hoặc dùng lại Volume phù hợp bằng Modal CLI/dashboard, đặt file theo đường dẫn tương đối bỏ tiền tố /weights.

#### Chuẩn bị từ môi trường trống

Tổng trọng số khi bật cả bốn mô hình: **196,28 GB** (196.282.598.650 byte, khoảng 182,80 GiB), chưa gồm image runtime, cache, tệp tạm và database. Chỉ tải mô hình cần bật. Kiểm tra chi phí lưu trữ và dung lượng đĩa trước. Ví dụ dưới đây dành cho người vận hành, không phải tác vụ CI; không chạy khi chỉ muốn thử CPU mock.

| Mô hình | Dung lượng GB (thập phân) |
|---|---:|
| Qwen | 93.67 |
| Ornith | 37.80 |
| Nanbeige | 35.20 |
| Muse | 29.61 |

Cài Hugging Face CLI (gói huggingface_hub) và Modal extras ở trên. Đăng nhập CLI của bạn, chọn profile/environment và thư mục trọng số **ngoài repository**. Ví dụ cho Ornith; tạo Volume một lần nếu chưa có, không ghi đè Volume hiện hữu:

```bash
set -euo pipefail
export MODAL_PROFILE=YOUR_MODAL_PROFILE
export MODAL_ENVIRONMENT=YOUR_MODAL_ENVIRONMENT
export WEIGHT_DIR=/path/to/weights/ornith
modal volume create multi-model-llm-text-ornith-weights --profile "$MODAL_PROFILE" --env "$MODAL_ENVIRONMENT"
hf download ornith-ai/Ornith-1.5-35B-A3B-GGUF Ornith-1.5-35B-Q8_0.gguf --revision 12393612fd4f730ff5aadc23e9b8f9648aa49ceb --local-dir "$WEIGHT_DIR"
test "$(wc -c < "$WEIGHT_DIR/Ornith-1.5-35B-Q8_0.gguf")" = 37802149280
(cd "$WEIGHT_DIR" && printf '%s  %s\n' de46c4baf4b4dd85ea438bb0f757f21c38841a353506579979bba114311658c3 Ornith-1.5-35B-Q8_0.gguf | sha256sum -c -)
modal volume put multi-model-llm-text-ornith-weights "$WEIGHT_DIR/Ornith-1.5-35B-Q8_0.gguf" /ornith-q8/ --profile "$MODAL_PROFILE" --env "$MODAL_ENVIRONMENT"
```

Lặp lại quy trình cho Nanbeige/Muse bằng trường source_repo, source_revision, filename, expected_bytes và expected_sha256 trong profile JSON được liên kết ở trên, cùng Volume/đường dẫn đích đúng trong bảng. Dừng nếu kiểm tra kích thước hoặc hash thất bại. Không dùng --force khi upload. Qwen: tải bốn shard chính xác từ repo và revision ở danh mục model, kiểm tra từng file với SHARDS của Strata adapter, rồi tạo verified-manifest.json theo cấu trúc ở trên; tải cả bốn file và manifest vào thư mục revision/UD-IQ4_XS của Volume Qwen.

Tạo Secret xác thực và PostgreSQL trong Modal dashboard tại đúng environment đã chọn: `multi-model-llm-text-postgresql` chứa URL PostgreSQL runtime (không dùng URL migration); `multi-model-llm-text-auth` chứa owner token, tùy chọn client digests và ba biến cấu hình GPU ở bước 4. Dùng tên và giá trị chính xác như bước 3–4, không đưa token/URL thật vào Git hoặc command history. Với Secret đã có, xem xét quyền truy cập và giữ các key đang sử dụng trước khi thay đổi. Script create_modal_secrets.py ở mục CPU chỉ hỗ trợ mode mock, không dùng để cấp cấu hình GPU. Tạo thêm Redis Secret chỉ cho gateway như mục autoscaling. Không cần tạo Secret hoặc database riêng cho từng model.

Sau khi xác minh trọng số, Secret, database và ngân sách, triển khai các worker đã bật trước rồi gateway. Ví dụ cho cả bốn model, cùng một profile và environment:

```bash
PYTHONPATH=src modal deploy modal_gpu_qwen.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
PYTHONPATH=src modal deploy modal_gpu_ornith.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
PYTHONPATH=src modal deploy modal_gpu_nanbeige.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
PYTHONPATH=src modal deploy modal_gpu_muse.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
PYTHONPATH=src modal deploy modal_app.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
```

Chỉ triển khai worker tương ứng với ID đã bật; không cần môi trường hoặc database riêng cho mỗi model. Dùng GET /health, GET /v1/models và GET có Bearer /v1/models/{model_id} để kiểm tra cấu hình, sau đó xem trước notebook. Không xem các GET là bằng chứng GPU sẵn sàng. Kiểm tra autoscaler thực tế theo mục dưới.

### So sánh GPU riêng lần đầu

Dùng gateway chung phía trên cho yêu cầu GPU mới. Request đã lưu vẫn tra cứu được qua GET theo client sở hữu; tuyến thực thi không nhận diện được chỉ cho phép đọc và không xác nhận danh tính runtime. Không gửi lại job chưa rõ kết quả. Xem [cấu hình GGUF](MODEL_CATALOG.vi.md) và [chính sách sử dụng](USAGE_POLICY.vi.md).

Sau khi triển khai worker chuẩn và gateway, mở [notebook](../notebooks/gpu_api_comparison.ipynb). Đặt cả `LLM_TEXT_API_BASE_URL` và `LLM_TEXT_API_BEARER_TOKEN` qua biến môi trường hoặc Colab/Kaggle Secrets; nếu thiếu, notebook yêu cầu nhập kín URL và token; giữ `SECRET_PROVIDER = "auto"` trừ khi cần chỉ định provider. Bật Internet trên Kaggle để truy cập gateway từ xa. Chọn `RUN_MODE = "preflight"` nếu muốn kiểm tra kết nối riêng. Để thử một model, chọn một ID và một đề, xem trước rồi chọn `RUN_MODE = "live"` khi chấp nhận chi phí GPU. Live tự kiểm tra kết nối. Mặc định bốn đề dự kiến 16 job. Xác minh văn bản non-mock và định danh runtime; giữ ID gốc để phục hồi bằng GET.

## Cấu hình autoscaling gateway và worker

Gateway hosted yêu cầu Secret `multi-model-llm-text-redis` chứa `LLM_TEXT_REDIS_URL=rediss://...` (TLS xác minh chứng chỉ). Dùng cùng Redis instance và `LLM_TEXT_REDIS_NAMESPACE` giữa các replica gateway, kể cả khi revision chồng lấn; cấu hình không eviction key bảo mật. Redis dùng chung cho rate limit public và khóa peer. GPU worker và CPU mock worker tùy chọn không mount Redis. Quickstart offline không cần Redis.

Đặt biến trong shell triển khai từng entrypoint; mặc định mọi component min=0 và max=1.

| Component | Tiền tố ENV |
|---|---|
| Gateway | `LLM_TEXT_GATEWAY_` |
| Qwen | `LLM_TEXT_QWEN_` |
| Ornith | `LLM_TEXT_ORNITH_` |
| Nanbeige | `LLM_TEXT_NANBEIGE_` |
| Muse | `LLM_TEXT_MUSE_` |

Nối `MIN_CONTAINERS` hoặc `MAX_CONTAINERS` vào tiền tố. Giá trị phải thỏa 0 ≤ min ≤ max ≤ 100 và max ≥ 1. Giữ min bằng 0 nếu chưa chủ động chấp thuận chi phí container luôn chạy. Deploy với cấu hình mong muốn hoặc dùng Modal autoscaler cho function hiện có. Kiểm tra cấu hình thực tế và override:

```bash
modal function autoscaler settings \
  Multi-Model-LLM-Text-AI-Inference/llm_text_cpu_gateway \
  --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT --json
```

Trước khi tăng replica, xác minh danh tính qua ingress, Redis TLS và chính sách eviction, namespace dùng chung, quota nhà cung cấp và dung lượng kết nối PostgreSQL. Test nhiều instance local không chứng minh deployment hosted nhiều replica. Audit và in-flight accounting vẫn theo process; inference đã xác thực không bị áp quota ở ứng dụng.

## Cấu hình triển khai linh hoạt

Helper CPU-only `create_modal_secrets.py` nhận tùy chọn `LLM_TEXT_REDIS_URL` dùng TLS để tạo Secret Redis thứ ba; mặc định dry-run, không ghi đè. Port demo CPU local có thể chọn bằng `LLM_TEXT_LOCAL_PORT` (mặc định 8000), vẫn chỉ bind loopback.


Mặc định vẫn là bốn profile cố định đã ghi nhận trên L40S; cho phép cấu hình không đồng nghĩa đã kiểm chứng GPU khác. Người dùng tự chọn Modal profile/environment, PostgreSQL, Redis và owner token, không phụ thuộc tài khoản tác giả. Dùng `LLM_TEXT_GATEWAY_APP_NAME`, `LLM_TEXT_{QWEN,ORNITH,NANBEIGE,MUSE}_APP_NAME`, `LLM_TEXT_{QWEN,ORNITH,NANBEIGE,MUSE}_WEIGHTS_VOLUME`, `LLM_TEXT_AUTH_SECRET_NAME`, `LLM_TEXT_DATABASE_SECRET_NAME` và `LLM_TEXT_REDIS_SECRET_NAME` để đổi tên tài nguyên. Gateway và worker tương ứng phải thống nhất app name, worker environment; job bền vững giữ route identity gốc. Không thay binding khi còn job chưa xác định kết quả. Volume phải tồn tại; không tự tạo Secret.

Xem [.env.example](../.env.example) về các giá trị triển khai. Mỗi GPU component chuẩn hỗ trợ `GPU`, `CPU`, `MEMORY_MIB`, `TIMEOUT_SECONDS` với prefix `LLM_TEXT_<COMPONENT>_`. Qwen hỗ trợ thêm `STARTUP_TIMEOUT_SECONDS`; Qwen và Nanbeige hỗ trợ `SCALEDOWN_SECONDS`. Runtime tham chiếu dùng một GPU; không tuyên bố tương thích nhiều GPU, quantization hay engine khác. Không tự retry GPU. Timeout gateway phải lớn hơn chat deadline ít nhất 30 giây. Port loopback và đường dẫn artifact là quy ước nội bộ container.

Các worker llama.cpp chuẩn hỗ trợ `CONTEXT_SIZE`, `GPU_LAYERS`, `THREADS`, `BATCH_SIZE` và `UBATCH_SIZE` cùng prefix. Context 0 chọn context native, riêng Nanbeige native mặc định và giới hạn tối đa 16384; GPU layers nhận số nguyên hoặc `auto`. Micro-batch không vượt batch. Strata giữ lệnh text-only đã pin; không mở tùy chọn engine chưa hỗ trợ. Người vận hành phải xác minh tài nguyên và tương thích runtime của cấu hình riêng. Không thay số liệu benchmark lịch sử.

Metrics GPU báo tên thiết bị quan sát được (bỏ prefix NVIDIA) hoặc null nếu không quan sát được. Notebook mẫu nhận `EXPECTED_GPU_BY_MODEL`, ánh xạ model ID sang tên GPU quan sát mong đợi, mặc định L40S; định danh thiếu hoặc không khớp không được xem là đã xác minh.

PostgreSQL remote cho GPU cần TLS rõ ràng (`require`, `verify-ca` hoặc `verify-full`). Tiếp tục chặn database hệ thống; danh sách database lưu trữ/cấm riêng của người vận hành đặt qua `LLM_TEXT_GPU_DENIED_DATABASES` (phân cách dấu phẩy) ở cả gateway và worker. Khi nâng cấp, giữ denylist riêng nếu có. Không bỏ schema verification và fencing. URL GPU phải khai báo host/user/password/database rõ ràng, không override định danh bằng query. Các cấu hình gateway không nhạy cảm được chuyển từ deployment shell; credential chỉ qua Secret.

## Cấu hình bảo mật gateway

Bảo vệ truy cập công khai/ẩn danh (không giới hạn inference đã xác thực) có các biến tương thích là `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (mặc định `120`) và `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (mặc định `2000`). Audit ẩn dữ liệu nhạy cảm có thể bật bằng `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` kèm `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (mặc định `120`); cần cấu hình nơi thu thập INFO logs riêng. Xem [.env.example](../.env.example), [Bảo mật](SECURITY.vi.md) và [Xoay vòng token](TOKEN_ROTATION.vi.md). Khi dùng Redis, giới hạn áp dụng toàn deployment; tên biến PER_PROCESS cũ đại diện tổng giới hạn hosted.

### Cấu hình tăng cường CPU gateway

Các giá trị sau chỉ có hiệu lực trong CPU gateway process và cần được điều chỉnh sau khi đo hạ tầng PostgreSQL/ingress thực tế; mặc định không phải cam kết production SLA:

| Biến | Mặc định | Tác dụng |
|---|---:|---|
| `LLM_TEXT_TRUSTED_PROXY_CIDRS` | rỗng | Danh sách CIDR của proxy socket được tin cậy; không bật trên Modal khi chưa xác minh ASGI client scope |
| `LLM_TEXT_MAX_INFLIGHT_REQUESTS` | cũ | Giữ tương thích; HTTP in-flight chỉ là metrics, không chặn admission |
| `LLM_TEXT_MAX_INFLIGHT_REQUESTS_PER_PEER` | cũ | Giữ tương thích; không có trần in-flight theo peer |
| `LLM_TEXT_REQUEST_BODY_TIMEOUT_SECONDS` | 30 | Thời gian đọc body tối đa; quá hạn trả HTTP 408 |
| `LLM_TEXT_CHAT_WAIT_SECONDS` | 240 | Deadline phản hồi chat (10–240 giây); timeout gateway 300 giây |
| `LLM_TEXT_POSTGRES_POOL_SIZE` | 5 | SQLAlchemy PostgreSQL pool connections mỗi process |
| `LLM_TEXT_POSTGRES_MAX_OVERFLOW` | 5 | Số kết nối PostgreSQL bổ sung mỗi process |
| `LLM_TEXT_POSTGRES_POOL_TIMEOUT_SECONDS` | 5 | Thời gian chờ kết nối pool |
| `LLM_TEXT_POSTGRES_STATEMENT_TIMEOUT_MS` | 30000 | Timeout câu lệnh PostgreSQL tại server |
| `LLM_TEXT_POSTGRES_LOCK_TIMEOUT_MS` | 5000 | Timeout chờ PostgreSQL lock |

Uvicorn local giữ nguyên socket peer nhờ `proxy_headers=False`. Reverse proxy ở bên ngoài **phải** ghi đè hoặc nối thêm `X-Forwarded-For` trước khi có thể bật trusted CIDRs an toàn. Lỗi pool/operational của SQLAlchemy trả HTTP 503/`Retry-After: 2`, không để lộ SQL hoặc token. Khi POST không rõ kết quả, phải phục hồi theo `request_id` gốc trước khi gửi request mới. Dự án **chưa có** timeout toàn bộ quá trình xử lý request hoặc quota GPU concurrency ở ứng dụng. Xem thêm [Bảo mật](SECURITY.vi.md).

Script xoay vòng token chỉ sửa `.env` local riêng tư, **không tự đồng bộ provider Secrets** hoặc tự nạp biến vào gateway. Người quản trị phải dùng đúng cơ chế Secret/deployment để áp dụng.

## Cấp Modal Secrets cho CPU Gateway (tự chọn thực hiện)

Gateway đọc `LLM_TEXT_API_BEARER_TOKEN` làm token owner. Với hệ thống đã triển khai, bổ sung khóa chuẩn chứa đúng token owner hiện hữu trong Secret xác thực trước khi triển khai gateway mới; giữ nguyên các khóa khác và cấu hình rollback cho đến khi nghiệm thu chỉ đọc. Đổi tên khóa không phải là xoay vòng token.

`modal_app.py` gắn Secret xác thực và database riêng: `multi-model-llm-text-auth` cho `LLM_TEXT_API_BEARER_TOKEN`, danh sách hash client tùy chọn và `LLM_TEXT_MODE=mock`; `multi-model-llm-text-postgresql` chỉ chứa `LLM_TEXT_DATABASE_URL`. Tạo thêm Redis Secret chỉ dành cho gateway trước khi deploy. Gateway không nhận token Hugging Face hoặc credential migration. CPU Gateway Modal và một lượt chạy worker mock từ xa đã được nghiệm thu trong môi trường riêng; đây không phải bước tự động của CI.

Trước khi deploy, sao lưu database và chạy Alembic từ URL writer riêng tư, không đưa URL writer vào Gateway Secret:

```bash
export LLM_TEXT_MIGRATION_DATABASE_URL='postgresql+psycopg://USER:PRIVATE_PASSWORD@HOST:5432/DATABASE'
PYTHONPATH=src python -m alembic -c db/alembic.ini upgrade head
PYTHONPATH=src python -m alembic -c db/alembic.ini current --check-heads
```

Tạo file riêng quyền `0600` chứa `LLM_TEXT_API_BEARER_TOKEN`, `LLM_TEXT_DATABASE_URL`, tùy chọn `LLM_TEXT_CLIENT_KEY_HASHES_JSON` và `LLM_TEXT_MODE=mock`. Chạy dry-run và chỉ áp dụng khi đã xác minh đúng tài khoản, profile và environment Modal:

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

Với một attempt bị treo, dùng `reconcile --job-id JOB_UUID --run-id RUN_UUID` ở chế độ dry-run, sau đó thêm `--apply` nếu phù hợp. Chỉ đánh dấu attempt stale được chỉ định là uncertain; không spawn hoặc retry GPU run.
