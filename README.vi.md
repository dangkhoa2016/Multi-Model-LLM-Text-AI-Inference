# Multi-Model LLM Text AI Inference

[![CPU/PostgreSQL CI](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml)
[![Phiên bản mã nguồn](https://img.shields.io/badge/version-1.0.0-orange)](VERSION)
[![MIT License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![CPU mock mặc định](https://img.shields.io/badge/inference-CPU%20mock-6A5ACD)
[![Docs EN/VI](https://img.shields.io/badge/docs-EN%20%7C%20VI-2ea44f)](docs/README.vi.md)

> 🌐 Language / Ngôn ngữ: [English](README.md) | **Tiếng Việt**

README này mô tả bản mã nguồn đang mở. [Tag `v1.0.0`](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/tree/v1.0.0) cố định snapshot của phiên bản đó.

Gateway FastAPI **tự triển khai, ưu tiên CPU** để sinh văn bản trên nhiều model riêng tư, kèm hợp đồng API query/report có cấu trúc được validate bằng CPU mock giả lập. **Inference GPU riêng hiện chỉ hỗ trợ văn bản `general_chat`, chưa sinh JSON-schema có cấu trúc trực tiếp.** Hệ thống có xác thực, job bất đồng bộ theo từng client, PostgreSQL dùng chung, idempotency và truy xuất an toàn. Tích hợp báo cáo tài chính với Rails chỉ là một ví dụ sử dụng, không phải điều kiện bắt buộc.

[Chạy với curl](#chạy-thử-với-curl) · [Kiểm thử GPU API trong Jupyter](#notebook-jupyter)

Mặc định gateway trả kết quả CPU mock, không cần GPU hoặc weights. Đến ngày 22/11/2026, **bốn model chính và hai biến thể Q8_0 tùy chọn** đã hoàn thành GPU E2E riêng tư trên L40S. Kết quả xác nhận triển khai và sinh văn bản thật, không chứng minh chất lượng, throughput khi có tải hay cam kết chi phí. Xem [ma trận nghiệm thu](docs/QUALIFICATION_MATRIX.vi.md) và [chính sách sử dụng](docs/USAGE_POLICY.vi.md).

## Tổng quan nhanh

- **Mặc định:** CPU mock cục bộ với SQLite; không cần tài khoản cloud hay GPU.
- **Inference riêng tư:** chủ động chọn GPU mode; một PostgreSQL dùng chung để lưu job.
- **Sáu cấu hình đã nghiệm thu:** bốn model chính cùng hai biến thể Ornith/Nanbeige Q8_0 tùy chọn.
- **Không quota nhân tạo:** request đã xác thực không có trần job/ngày, GPU/ngày hay pending-run; vẫn giữ bảo mật và giới hạn vật lý.
- **Bằng chứng:** [GPU E2E](docs/QUALIFICATION_MATRIX.vi.md), [GitHub Release](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0), [chính sách sử dụng](docs/USAGE_POLICY.vi.md).


## Chạy thử với curl

Từ thư mục gốc của checkout, dùng Bash, Python 3.11+ và curl. Gateway dùng SQLite và chạy mô phỏng trên CPU. Bước cài gói có thể cần Internet. Các request chạy trên localhost.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .

(
  set -e
  export LLM_TEXT_MODE=mock
  export LLM_TEXT_DATABASE_URL='sqlite:///./llm_text_local.sqlite3'
  export LLM_TEXT_OWNER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  API_BASE='http://127.0.0.1:8000'

  if curl -s --max-time 1 -o /dev/null "$API_BASE/health"; then
    printf '%s\n' 'Cổng 8000 đang được sử dụng.' >&2
    exit 1
  fi

  llm-text-gateway &
  gateway_pid=$!
  trap 'kill "$gateway_pid" 2>/dev/null || true; wait "$gateway_pid" 2>/dev/null || true' EXIT
  for attempt in $(seq 1 30); do
    if curl -fsS --max-time 1 "$API_BASE/health" >/dev/null 2>&1; then break; fi
    kill -0 "$gateway_pid"
    sleep 1
  done
  curl -fsS "$API_BASE/health"
  printf '\n'

  REQUEST_ID="$(python -c 'import uuid; print(uuid.uuid4())')"
  IDEMPOTENCY_KEY="$(python -c 'import uuid; print(uuid.uuid4())')"
  curl --fail-with-body -sS -w '\nPOST HTTP %{http_code}\n' \
    -X POST "$API_BASE/v1/jobs/generations" \
    -H "Authorization: Bearer $LLM_TEXT_OWNER_TOKEN" \
    -H 'Content-Type: application/json' \
    -H "Idempotency-Key: $IDEMPOTENCY_KEY" \
    --data "{\"request_id\":\"$REQUEST_ID\",\"model\":\"finance_assistant\",\"purpose\":\"general_chat\",\"messages\":[{\"role\":\"user\",\"content\":\"Xin chào\"}]}"
  curl --fail-with-body -sS -w '\nGET HTTP %{http_code}\n' \
    "$API_BASE/v1/jobs/by-request/$REQUEST_ID" \
    -H "Authorization: Bearer $LLM_TEXT_OWNER_TOKEN"
)
```

Kết quả mong đợi gồm POST `202`, GET `200`, cùng `job_id`, trạng thái `completed` và `result.synthetic=true`. Dùng request ID và idempotency key mới cho mỗi job mới. Gửi lại đúng payload và key trả `200` với job đã có. Nếu mất phản hồi POST, dùng cùng token và request ID để tra cứu. Script tự dừng gateway khi kết thúc.

## Notebook Jupyter

Mở [notebook kiểm thử GPU API](notebooks/gpu_api_comparison.ipynb) trong Jupyter, Colab hoặc Kaggle. Để chạy Jupyter cục bộ với Python 3.11 trở lên, dùng `python -m pip install -e '.[notebook]'` từ thư mục gốc của repo rồi chạy `jupyter lab`. Chọn **Run All** với cấu hình mặc định để xem kế hoạch mà không cần URL hay thông tin xác thực. Đổi `COMPARISON_RUN_ID` trong notebook khi chủ động bắt đầu thí nghiệm mới hoặc thay weights/runtime đã triển khai; giữ nguyên khi cần phục hồi job chưa rõ trạng thái trong cùng kernel. Sau khi restart kernel, dùng **tra cứu request đã lưu chỉ qua GET**: đặt `RUN_SAVED_REQUEST_LOOKUP = True`, `SAVED_REQUEST_ID` và `SAVED_MODEL_ID` trong **cell cấu hình đầu tiên**, dùng gateway HTTPS cũ và token của đúng client gốc. Giữ `RUN_LIVE_INFERENCE = False`; hai chế độ loại trừ nhau và tra cứu không gửi job mới (kể cả khi HTTP 404).

Để suy luận thật, cấu hình URL HTTPS và Bearer token của **gateway GPU riêng do bạn triển khai**, chọn model, rồi chủ động bật `RUN_LIVE_INFERENCE = True`. Chế độ preview mặc định không gọi mạng; lựa chọn live mặc định gửi tuần tự một bài thử cho Qwen, Ornith Q6_K và Nanbeige Q6_K. Có thể chọn thêm Muse Q8_0 và hai biến thể Q8_0. **Không có quota job đã xác thực hay GPU reservation/ngày do ứng dụng tự áp đặt.** GPU thật vẫn tính phí theo nhà cung cấp và chịu giới hạn tài nguyên phần cứng.

Notebook so sánh GPU bằng các request **`POST /v1/jobs/generations` gửi tuần tự**; không dùng `POST /v1/jobs/benchmarks`. Endpoint benchmark hiện **chỉ chạy CPU mock** và trả `422` với GPU mode riêng. Xem [phương pháp benchmark](docs/BENCHMARK.vi.md).

## Ranh giới kiến trúc

```text
Ứng dụng/client đáng tin cậy (Rails tùy chọn)
   └── HTTPS → FastAPI CPU gateway
                 ├── GET công khai: /, /health, /v1/models
                 ├── Bearer token + quyền sở hữu job theo client
                 ├── PostgreSQL (SQLite chỉ để phát triển local)
                 ├── idempotency + model registry
                 └── CPU mock giả lập tại Gateway hoặc worker CPU Modal tùy chọn (không GPU)

Inference GPU riêng tư (chủ động bật; worker độc lập, cấp phát theo nhu cầu):
Qwen UD-IQ4_XS (Strata); Ornith Q6_K hoặc Q8_0 tùy chọn (llama.cpp);
Nanbeige Q6_K hoặc Q8_0 tùy chọn (llama.cpp); Muse Q8_0 (llama.cpp).
```


## Bảo mật và vận hành

Landing page **song ngữ Anh/Việt** có sơ đồ kiến trúc, các model ứng viên và luồng API; không tải script ngoài hoặc kích hoạt inference. `/`, `/health` và `/v1/models` chỉ phục vụ trên CPU, không tự chạy GPU; các endpoint chi tiết model, job và metrics owner yêu cầu Bearer token.

**Thuật ngữ:** *Idempotency* tránh thực hiện lại cùng một request; *fencing* ràng buộc mỗi attempt với claim token riêng; *digest* của client token là giá trị SHA-256 một chiều, không phải token gốc.

Gateway đã có **giới hạn request trước xác thực theo peer và toàn process**, khóa peer sau ba lần nhập sai token, phát hiện digest trùng giữa client/owner, security headers, HTTP metrics an toàn và access audit tùy chọn với số lượng bản ghi giới hạn. `GET /v1/ops/metrics` chỉ dành cho owner, trả nhóm HTTP status, nhóm route, lý do từ chối và thống kê latency. Các bộ đếm HTTP và khóa xác thực vẫn **chỉ tồn tại trong CPU gateway process**, không phải rate limiter phân tán giữa nhiều replica.

Script **thay token offline, dry-run trước khi áp dụng** nằm tại `scripts/deployment/rotate_api_tokens.py`; xem [hướng dẫn xoay vòng token](docs/TOKEN_ROTATION.vi.md). Token từng client có thể stage digest mới, chuyển credential và finalize mà không đổi quyền sở hữu job. Script chỉ sửa file `.env` riêng tư quyền `0600`; cập nhật provider Secret, restart gateway và nghiệm thu do người quản trị thực hiện. Thay owner token không bảo đảm zero-downtime.

## Danh mục model và nghiệm thu L40S

| Model ID | Nguồn | Quant thử đầu tiên | Trạng thái |
|---|---|---|---|
| `qwen3p8_flash_next` | [Unsloth Qwen3.8-Flash-Next GGUF](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF) | `UD-IQ4_XS` | E2E L40S PASS trong môi trường riêng; Strata chọn `UD-IQ4_XS-v31` |
| `ornith_1_5_35b_a3b` | [Ornith-1.5-35B-A3B GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q6_K` | E2E L40S PASS trong môi trường riêng |
| `nanbeige4_3_33b` | [Nanbeige4.3-33B GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q6_K` | E2E L40S PASS trong môi trường riêng |
| `muse_glimmer_30b` | [Muse-Glimmer-30B GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF) | `Q8_0` | E2E L40S PASS trong môi trường riêng; catalog mặc định cần chọn chủ động |
| `ornith_1_5_35b_a3b_q8` | [Ornith-1.5-35B-A3B GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q8_0` | **Biến thể Q8 tùy chọn**; E2E L40S PASS trong môi trường riêng; Q6_K vẫn là mặc định |
| `nanbeige4_3_33b_q8` | [Nanbeige4.3-33B GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q8_0` | **Biến thể Q8 tùy chọn**; E2E L40S PASS trong môi trường riêng; Q6_K vẫn là mặc định |

Catalog công khai `GET /v1/models` chỉ hiển thị **ba ID không tùy chọn**: Qwen, Ornith Q6_K và Nanbeige Q6_K. Muse và hai biến thể Ornith/Nanbeige Q8_0 bị ẩn; chi tiết model có Bearer chỉ khả dụng cho optional model đúng private GPU mode đang bật. Xem [API contract](docs/API_CONTRACT.vi.md).

Các alias `finance_assistant`, `query_planner`, `report_analyst` chỉ là cấu hình ví dụ, không phải xếp hạng chất lượng. Cả bốn model đã chạy E2E thật trên L40S trong môi trường riêng, nhưng chưa nghiệm thu throughput tải, chất lượng, chi phí USD thực tế hay production. Qwen dùng bốn shard Unsloth GGUF đã xác minh (`UD-IQ4_XS`), selector Strata v3.1 `UD-IQ4_XS-v31`, GPU L40S với giới hạn RAM host 96 GiB. Xem [danh mục model](docs/MODEL_CATALOG.vi.md).

## Các API

| Method | Endpoint | Quyền |
|---|---|---|
| `GET` | `/` | Landing page EN/VI công khai |
| `GET` | `/health` | CPU liveness công khai |
| `GET` | `/v1/models` | Catalog metadata công khai |
| `GET` | `/v1/models/{model_id}` | Bearer |
| `POST` | `/v1/jobs/generations` | Bearer |
| `POST` | `/v1/jobs/benchmarks` | Bearer, `opt_in=true`. Mode GPU riêng trả `422` |
| `GET` | `/v1/jobs/{job_id}` | Bearer, chỉ client sở hữu |
| `GET` | `/v1/jobs/by-request/{request_id}` | Bearer, chỉ client sở hữu |
| `POST` | `/v1/jobs/{job_id}/runs/{run_id}/retry` | Bearer của client sở hữu, run `failed` mới nhất. Mode GPU riêng trả `409` |
| `GET` | `/v1/ops/metrics` | Chỉ owner Bearer |

Khi dùng `purpose=query_planning`, cần `response_format={"type":"json_schema","schema_id":"finance_query_plan_v1"}` và `context` có `today`, `timezone`, `locale`. Schema chặt chẽ phân biệt dấu `>` và `>=` cho số tiền. Rails phải validate lại, resolve Tag theo workspace, sau đó mới chạy logic đã kiểm thử. **Phạm vi GPU hiện tại:** Gateway kiểm tra schema query/report trong **CPU mock giả lập** (không phải đầu ra AI thật). Các mode GPU riêng hiện **chỉ hỗ trợ `purpose=general_chat` và `response_format.type=text`**; `query_planning/json_schema` trả HTTP 422. Chưa hỗ trợ sinh finance plan có cấu trúc từ GPU thật.

`model_config` hỗ trợ `temperature`, `top_p`, `max_output_tokens`, `stop`; hợp đồng benchmark CPU mock có thêm `model_configs` để ghi đè cấu hình chung theo từng model đã chọn, không thực thi GPU benchmark; option ngoài danh sách bị 422. Endpoint model detail cung cấp giới hạn. Chưa chứng minh native JSON constrained decoding, tool calling hay reasoning config; chế độ mock không dùng options để sinh văn bản. CPU mock không lưu hoặc trả về giá trị của chuỗi `stop`, dù chúng vẫn tham gia đối chiếu idempotency.

### Ví dụ tích hợp tùy chọn: báo cáo tài chính Rails

Rails kiểm soát user/workspace, xác minh Tag thuộc workspace, bộ lọc ActiveRecord, báo cáo từ `effective_confirmed`, xử lý correction và số tiền bằng BigDecimal. LLM chỉ **đề xuất** query/report plan hoặc diễn giải số liệu Rails đã tính; không sinh SQL để thực thi, không sửa ledger. Kết quả OCR chưa được người dùng xác nhận không trở thành dữ liệu confirmed.

## Đặc tính vận hành và giới hạn

Gateway ưu tiên CPU với Bearer authentication, token hash theo client, kiểm tra input, bảo vệ lưu lượng **trước xác thực** theo process, job riêng từng client, idempotency và claim fencing. Bản ghi quota legacy có thể còn trong PostgreSQL nhưng không chặn inference đã xác thực. Các mode GPU riêng cho Qwen, Ornith Q6_K/Q8_0, Nanbeige Q6_K/Q8_0 và Muse Q8_0 đã hoàn thành E2E với PostgreSQL chung. Mặc định `LLM_TEXT_MODE=mock` không khởi chạy GPU. Chưa chứng minh Redis rate-limit phân tán, giới hạn chi phí USD thực, heartbeat/lease recovery, production đa replica, tích hợp Rails production hay chất lượng đầu ra. Không có HTTP GPU công khai. Không dùng kết quả mock để quyết định tài chính.

PostgreSQL cần chạy Alembic có phiên bản với `LLM_TEXT_MIGRATION_DATABASE_URL` riêng tư trước khi khởi động; SQLite chỉ để chạy local một process. `modal_app.py` gắn hai Secret tách biệt cho auth/database. Gateway CPU và một lượt gọi worker CPU mock từ xa đã được nghiệm thu trong môi trường triển khai riêng với Modal call ID lưu bền vững và idempotent recovery; Gateway đã trở về `mock`. Kết quả này không phải nghiệm thu ingress production hoặc GPU. Xem [Hướng dẫn triển khai](docs/DEPLOYMENT.vi.md), [Bảo mật](docs/SECURITY.vi.md), [Async reliability](docs/ASYNC_RELIABILITY.vi.md), [Token rotation](docs/TOKEN_ROTATION.vi.md).

## Tài liệu

[API contract](docs/API_CONTRACT.vi.md) · [Kiến trúc](docs/ARCHITECTURE.vi.md) · [Danh mục model](docs/MODEL_CATALOG.vi.md) · [Chính sách không quota](docs/USAGE_POLICY.vi.md) · [Muse Q8](docs/MUSE_Q8_PREFLIGHT.vi.md) · [Ứng viên Q8](docs/Q8_CANDIDATES.vi.md) · [Ma trận nghiệm thu](docs/QUALIFICATION_MATRIX.vi.md) · [Cấu hình model](docs/MODEL_CONFIGURATION.vi.md) · [Kế hoạch truy vấn tài chính](docs/FINANCE_QUERY_PLANS.vi.md) · [Client integration](docs/CLIENT_INTEGRATION.vi.md) · [Vận hành](docs/OPERATIONS.vi.md) · [Benchmark](docs/BENCHMARK.vi.md) · [Nghiệm thu](docs/ACCEPTANCE.vi.md) · [Khắc phục lỗi](docs/TROUBLESHOOTING.vi.md)

Badge phiên bản là giá trị tĩnh; CI xác minh badge trùng `VERSION` và `pyproject.toml` trên mỗi bản mã nguồn. Xem [chỉ mục bằng chứng](docs/EVIDENCE_INDEX.vi.md) để phân biệt snapshot của tag `v1.0.0`, SHA của run CI lịch sử và kết quả CI theo bản mã nguồn. Giấy phép MIT áp dụng cho mã nguồn dự án. Trọng số model và runtime upstream có [điều khoản riêng](models/THIRD_PARTY_NOTICES.vi.md).

**Định hướng:** mã nguồn inference văn bản tự triển khai và ví dụ có thể tái lập cho người dùng vận hành instance riêng; không phải API hosted công khai, sản phẩm tư vấn tài chính hoặc SaaS multi-tenant thương mại.

[Tài liệu tổng hợp](docs/README.vi.md) · [Ghi chú MIT](LICENSE-NOTES.vi.md) · [Giấy phép model ứng viên](models/LICENSES.vi.md)
