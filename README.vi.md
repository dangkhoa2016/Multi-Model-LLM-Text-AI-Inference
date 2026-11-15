# Multi-Model LLM Text AI Inference

[English](README.md) | **Tiếng Việt**

Dịch vụ suy luận ngôn ngữ theo kiến trúc **model-agnostic**, ưu tiên CPU gateway, model registry/alias, hợp đồng FastAPI ổn định, schema JSON chặt chẽ và asynchronous jobs có xác thực, phân quyền cùng idempotency. Hướng tới tích hợp Rails nhưng **không cho LLM truy cập database tài chính** hoặc tự quyết định số liệu kế toán.

**Phạm vi mã nguồn hiện tại:** nền tảng **CPU-only**, kiểm thử được, phản hồi mock giả lập minh bạch. **Chưa khởi chạy GPU L40S, chưa tải weights, chưa xác minh engine, chưa benchmark model thật**. Catalog không chứng minh model sẵn sàng. Dự án có file version `1.0.0`, **chưa có GitHub release/tag**.

## Ranh giới kiến trúc

```text
Rails / trusted client
   └── HTTPS → FastAPI CPU gateway
                 ├── GET công khai: /, /health, /v1/models
                 ├── Bearer token + owner scope cho jobs
                 ├── PostgreSQL (SQLite chỉ để phát triển local)
                 ├── idempotency + model registry
                 └── CPU mock sinh output giả (không GPU)

Tương lai, cần phê duyệt riêng: Qwen Strata / Ornith GGUF / Nanbeige GGUF
                              chạy trong GPU worker độc lập theo nhu cầu.
```

Rails kiểm soát user/workspace, xác minh Tag thuộc workspace, bộ lọc ActiveRecord, báo cáo từ `effective_confirmed`, xử lý correction và số tiền bằng BigDecimal. LLM chỉ **đề xuất** query/report plan hoặc diễn giải số liệu Rails đã tính; không sinh SQL để thực thi, không sửa ledger. Kết quả OCR chưa được người dùng xác nhận không trở thành dữ liệu confirmed.

## Chạy thử CPU offline — không tốn GPU

Yêu cầu Python 3.11+, token test riêng tư, localhost; không cần Modal.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'

export LLM_TEXT_MODE=mock
export LLM_TEXT_DATABASE_URL='sqlite:///./llm_text_local.sqlite3'
export LLM_TEXT_OWNER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"

pytest -q
llm-text-gateway
```

Mở [trang chủ](http://127.0.0.1:8000/?lang=vi), [health](http://127.0.0.1:8000/health), [model catalog](http://127.0.0.1:8000/v1/models) sau khi chạy gateway local. Đừng đưa Bearer token vào browser code, ảnh chụp, notebook công khai hay issue.

## Bảo mật và vận hành

Landing page **song ngữ Anh/Việt** có sơ đồ kiến trúc, các model ứng viên và luồng API; không tải script ngoài hoặc kích hoạt inference. `/`, `/health` và `/v1/models` chỉ phục vụ trên CPU, không tự chạy GPU; các endpoint chi tiết model, job và metrics owner yêu cầu Bearer token.

Gateway đã có **giới hạn request trước xác thực theo peer và toàn process**, khóa peer sau ba lần nhập sai token, phát hiện digest trùng giữa client/owner, security headers, HTTP metrics an toàn và access audit tùy chọn với số lượng bản ghi giới hạn. `GET /v1/ops/metrics` chỉ dành cho owner, trả nhóm HTTP status, nhóm route, lý do từ chối và thống kê latency. Các bộ đếm HTTP và khóa xác thực vẫn **chỉ tồn tại trong CPU gateway process**, không phải rate limiter phân tán giữa nhiều replica.

Script **thay token offline, dry-run trước khi áp dụng** nằm tại `scripts/deployment/rotate_api_tokens.py`; xem [hướng dẫn xoay vòng token](docs/TOKEN_ROTATION.vi.md). Token từng client có thể stage digest mới, chuyển credential và finalize mà không đổi quyền sở hữu job. Script chỉ sửa file `.env` riêng tư quyền `0600`; cập nhật provider Secret, restart gateway và nghiệm thu do người quản trị thực hiện. Thay owner token không bảo đảm zero-downtime.

## Các model ứng viên

| Model ID | Nguồn | Quant thử đầu tiên | Trạng thái |
|---|---|---|---|
| `qwen3p8_flash_next` | Qwen3.8-Flash-Next qua Strata | `UD-IQ4_XS` | đã cấu hình, chưa xác minh |
| `ornith_1_5_35b_a3b` | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `Q6_K` | đã cấu hình, chưa xác minh |
| `nanbeige4_3_33b` | `CVLTAI/Nanbeige4.3-33B-GGUF` | `Q6_K` | đã cấu hình, chưa xác minh |
| `muse_glimmer_30b` | `meta-models/Muse-Glimmer-30B-GGUF` | `Q4_K_M` | optional, chưa bật |

Alias mẫu gồm `finance_assistant`, `query_planner`, `report_analyst`. Đây là **cấu hình ví dụ**, không phải kết luận model nào tốt nhất. Cần kiểm license, pin artifact SHA, engine/chat template, giới hạn RAM/VRAM và benchmark trước GPU. Với Qwen, kế hoạch chỉ thử **L40S 48 GB + hard 96 GiB RAM**, bắt đầu `UD-IQ4_XS`; không tự tăng RAM nếu thất bại.

## Các API

| Method | Endpoint | Quyền |
|---|---|---|
| `GET` | `/` | Landing page EN/VI công khai |
| `GET` | `/health` | CPU liveness công khai |
| `GET` | `/v1/models` | Catalog metadata công khai |
| `GET` | `/v1/models/{model_id}` | Bearer |
| `POST` | `/v1/jobs/generations` | Bearer |
| `POST` | `/v1/jobs/benchmarks` | Bearer, `opt_in=true` |
| `GET` | `/v1/jobs/{job_id}` | Bearer, chỉ client sở hữu |
| `GET` | `/v1/jobs/by-request/{request_id}` | Bearer, chỉ client sở hữu |
| `POST` | `/v1/jobs/{job_id}/runs/{run_id}/retry` | Chỉ client sở hữu, run `failed` mới nhất |
| `GET` | `/v1/ops/metrics` | Chỉ owner Bearer |

Ví dụ gửi một job **CPU mock**. Dùng UUID mới cho yêu cầu thực sự mới; dùng lại UUID cũ khi retry đúng request.

```bash
export API_BASE='http://127.0.0.1:8000'
export REQUEST_ID="$(python -c 'import uuid; print(uuid.uuid4())')"
curl -sS -X POST "$API_BASE/v1/jobs/generations" \
  -H "Authorization: Bearer $LLM_TEXT_OWNER_TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: sample-generation-001' \
  --data "{\"request_id\":\"$REQUEST_ID\",\"model\":\"finance_assistant\",\"purpose\":\"general_chat\",\"messages\":[{\"role\":\"user\",\"content\":\"Xin chào\"}]}"
```

POST mới trả 202 và header `Location`; gửi lại đúng payload trả 200 với cùng `job_id`. Nếu mất acknowledgment, gọi **GET** `/v1/jobs/by-request/{request_id}` bằng chính Bearer token của client đó. Output mock có `mock=true`, `synthetic=true`; **không phải câu trả lời thực tế từ LLM**. Timing/tokens/RAM/VRAM/cost chưa đo phải là `null`.

Khi dùng `purpose=query_planning`, cần `response_format={"type":"json_schema","schema_id":"finance_query_plan_v1"}` và `context` có `today`, `timezone`, `locale`. Schema chặt chẽ phân biệt dấu `>` và `>=` cho số tiền. Rails phải validate lại, resolve Tag theo workspace, sau đó mới chạy logic đã kiểm thử.

`model_config` hỗ trợ `temperature`, `top_p`, `max_output_tokens`, `stop`; benchmark có thêm `model_configs` để ghi đè riêng từng model; option ngoài danh sách bị 422. Endpoint model detail cung cấp giới hạn. Chưa chứng minh native JSON constrained decoding, tool calling hay reasoning config; chế độ mock không dùng options để sinh văn bản.

## Bảo mật và giới hạn hiện tại

Nền tảng CPU có Bearer auth, per-client token hash, giới hạn body, pre-auth rate limiting, lockout process-local, HTTP metrics giới hạn, access audit tùy chọn, job ownership, idempotency bền vững và validation query/report plan. **Đã có:** quota theo ngày/model/poll từ DB, attempt và `claim_token` fencing, retry có điều kiện, stale reconciliation và terminal retention. **Chưa có:** GPU worker, heartbeat/lease recovery phân tán, Redis rate limits nhiều replica, ngân sách GPU, pin/checksum model, chính sách mã hóa/TTL raw data, nghiệm thu Modal hoặc tích hợp Rails production. `LLM_TEXT_MODE` mặc định là `mock`; mode `modal-cpu-mock` có CPU worker riêng nhưng chỉ được bật khi operator chủ động cấu hình và nghiệm thu. GPU mode không được phép. Không dùng kết quả mock để ra quyết định tài chính.

PostgreSQL cần chạy Alembic có phiên bản với `LLM_TEXT_MIGRATION_DATABASE_URL` riêng tư trước khi khởi động; SQLite chỉ để chạy local một process. `modal_app.py` gắn hai Secret tách biệt cho auth/database và định nghĩa CPU mock worker theo nhu cầu nhưng **chưa được deploy hoặc nghiệm thu**. Xem [Hướng dẫn triển khai](docs/DEPLOYMENT.vi.md), [Bảo mật](docs/SECURITY.vi.md), [Async reliability](docs/ASYNC_RELIABILITY.vi.md), [Token rotation](docs/TOKEN_ROTATION.vi.md).

## Tài liệu

[API contract](docs/API_CONTRACT.vi.md) · [Kiến trúc](docs/ARCHITECTURE.vi.md) · [Danh mục model](docs/MODEL_CATALOG.vi.md) · [Cấu hình model](docs/MODEL_CONFIGURATION.vi.md) · [Kế hoạch truy vấn tài chính](docs/FINANCE_QUERY_PLANS.vi.md) · [Client integration](docs/CLIENT_INTEGRATION.md) · [Vận hành](docs/OPERATIONS.vi.md) · [Benchmark](docs/BENCHMARK.md) · [Nghiệm thu](docs/ACCEPTANCE.md) · [Khắc phục lỗi](docs/TROUBLESHOOTING.md)

[Notebook CPU demo](notebooks/cpu_api_demo.ipynb) mặc định **không gửi POST, không benchmark, thậm chí không GET mạng**. CI cấu hình cả PostgreSQL 15 và kiểm thử concurrency giữa hai process (chưa có kết quả GitHub Actions vì repository đích chưa tồn tại). License MIT áp dụng cho mã nguồn tự viết; weights và runtime upstream theo license riêng ([thông báo](models/THIRD_PARTY_NOTICES.md)).

**Định hướng:** mã nguồn tự triển khai inference API độc lập cho nhiều ứng dụng, không phải dịch vụ hosted công khai, không phải sản phẩm tư vấn tài chính hoặc hệ thống multi-tenant billing hoàn chỉnh.
