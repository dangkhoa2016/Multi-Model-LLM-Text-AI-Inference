# Multi-Model LLM Text AI Inference

[![CI provider: CircleCI](https://img.shields.io/badge/CI-CircleCI-343434)](https://app.circleci.com/)
[![Phiên bản mã nguồn](https://img.shields.io/badge/version-1.0.0-orange)](VERSION)
[![MIT License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![CPU mock mặc định](https://img.shields.io/badge/inference-CPU%20mock-6A5ACD)
[![Docs EN/VI](https://img.shields.io/badge/docs-EN%20%7C%20VI-2ea44f)](docs/README.vi.md)

> 🌐 Language / Ngôn ngữ: [English](README.md) | **Tiếng Việt**

Gateway tự triển khai để suy luận văn bản qua API Chat Completions tương thích OpenAI. Bạn có thể chạy CPU mock trên máy cá nhân hoặc dùng gateway GPU riêng của Modal, với runtime được tái sử dụng và tác vụ lưu trên PostgreSQL.

[Chạy CPU mock](#chạy-thử-với-curl) · [Kiểm chứng benchmark](#notebook-benchmark-và-kiểm-chứng) · [Triển khai gateway GPU riêng](docs/DEPLOYMENT.vi.md#triển-khai-gpu-riêng)

## Tổng quan nhanh

- **API thống nhất:** Chat Completions tương thích OpenAI cho văn bản và API tác vụ bất đồng bộ; chọn model theo request.
- **Tác vụ được lưu trữ bền vững:** PostgreSQL, idempotency, claim fencing và tra cứu GET-only khi kết quả chưa rõ; phân quyền theo client.
- **Bốn GPU runtime:** Qwen UD-IQ4_XS (Strata); Ornith, Nanbeige và Muse Q8_0 (llama.cpp), tái sử dụng engine trong container.
- **Mặc định an toàn:** CPU mock cục bộ với SQLite; không cần GPU hay tài khoản cloud. GPU riêng chỉ chạy khi chủ động bật.
- **Kiểm chứng:** kết quả benchmark thực nghiệm và quy trình tái lập độc lập. Xem [phạm vi kiểm chứng](docs/VALIDATION.vi.md) và [chính sách sử dụng](docs/USAGE_POLICY.vi.md).

## Đánh giá GPU

Lượt so sánh live trên Kaggle ngày 13/12/2026 với NVIDIA L40S hoàn thành **36/36 job** (16 job một lượt và 20 lượt hội thoại trên bốn model), tổng **21.700 token** (5.405 đầu vào và 16.295 đầu ra) trong 20 phút 17 giây. Tất cả là yêu cầu mới, kết thúc tự nhiên và định danh runtime báo cáo khớp. Coverage telemetry trong phạm vi áp dụng: core 270/270, extended 585/585.

[CSV số liệu lịch sử](docs/data/gpu-comparison-fresh-36jobs.csv) · [Kết quả mới nhất và phương pháp](docs/BENCHMARK.vi.md)

![Measurement overview](docs/data/fresh-measurement-overview.png)

![Single-turn comparison](docs/data/fresh-single-turn-dashboard.png)

![Multi-turn comparison](docs/data/fresh-multi-turn-dashboard.png)

Các ảnh ở trên thể hiện lượt benchmark live ngày 13/12/2026 (21.700 token), được chụp bằng Chromium từ HTML output đã lưu của notebook với định dạng trình bày; không phải ảnh giao diện Kaggle và không chạy lại inference. CSV lịch sử thuộc lượt đo riêng 21.907 token. Số liệu mô tả cấu hình đã đo, không xếp hạng chất lượng hoặc chứng nhận GPU của revision hiện tại; xem [hợp đồng đo lường](docs/API_CONTRACT.vi.md#telemetry-inference-tùy-chọn).

Tên tài nguyên và cấu hình runtime không nhạy cảm có thể thay đổi mà không sửa mã nguồn. Xem [cấu hình triển khai](docs/DEPLOYMENT.vi.md#cấu-hình-triển-khai-linh-hoạt); L40S là cấu hình benchmark tham chiếu, không bảo đảm cho GPU khác.

## Kiến trúc hệ thống

```mermaid
flowchart LR
    C["Client / Notebook"] --> G["FastAPI Gateway"]
    G --> M["CPU mock"]
    M --> S[("SQLite")]
    G --> W["4 GPU workers trên Modal"]
    G <--> P[("PostgreSQL")]
    W <--> P
    G <--> R[("Redis")]
```

GPU workers chạy runtime riêng; PostgreSQL lưu job và kết quả, Redis bảo vệ gateway. Xem [kiến trúc](docs/ARCHITECTURE.vi.md).

## Chạy thử với curl

Nếu repository hạn chế quyền truy cập, đăng nhập GitHub trước khi clone tag hoặc tải notebook.

```bash
git clone --branch v1.0.0 https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference.git
cd Multi-Model-LLM-Text-AI-Inference
```

Chạy ví dụ bằng Bash, Python 3.11+ và curl 7.76+. Ví dụ chạy được trên máy cá nhân, không cần GPU hay tài khoản cloud.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
(
  set -eu
  API_BASE='http://127.0.0.1:8000'
  if curl -s --max-time 1 -o /dev/null "$API_BASE/health"; then
    echo 'Cổng 8000 đang được sử dụng.' >&2
    exit 1
  fi
  workdir="$(mktemp -d)"
  export LLM_TEXT_MODE=mock
  export LLM_TEXT_DATABASE_URL="sqlite:///$workdir/chat.sqlite3"
  export LLM_TEXT_API_BEARER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  llm-text-gateway &
  gateway_pid=$!
  trap 'kill "$gateway_pid" 2>/dev/null || true; wait "$gateway_pid" 2>/dev/null || true; rm -rf -- "$workdir"' EXIT
  for attempt in $(seq 1 30); do
    if curl -fsS --max-time 1 "$API_BASE/health" >/dev/null 2>&1; then break; fi
    kill -0 "$gateway_pid"
    sleep 1
  done
  curl -fsS "$API_BASE/health" >/dev/null
  CHAT_IDEMPOTENCY_KEY="$(python -c 'import uuid; print(uuid.uuid4())')"
  curl --fail-with-body -sS --max-time 15 "$API_BASE/v1/chat/completions" \
    -H "Authorization: Bearer $LLM_TEXT_API_BEARER_TOKEN" \
    -H 'Content-Type: application/json' \
    -H "Idempotency-Key: $CHAT_IDEMPOTENCY_KEY" \
    --data '{"model":"ornith_1_5_35b_a3b","messages":[{"role":"user","content":"Xin chào"}],"stream":false}'
  printf '\n'
)
```

Mong đợi HTTP 200 và câu trả lời CPU mock. Ví dụ dùng token tạm và tự dọn tiến trình gateway cùng cơ sở dữ liệu khi kết thúc. Xem [cách gửi tác vụ và khôi phục qua GET](docs/CLIENT_INTEGRATION.vi.md#chạy-thử-với-curl) để chạy với dữ liệu lưu lâu dài.

## Notebook benchmark và kiểm chứng

Notebook là công cụ kiểm thử và đo lường độc lập của gateway, không phải thành phần runtime hay yêu cầu để tích hợp API.

1. Mở [gpu_api_comparison.ipynb](notebooks/gpu_api_comparison.ipynb) trên GitHub rồi tải tệp gốc sau khi đăng nhập nếu quyền truy cập bị hạn chế. Mở tệp trong Jupyter hoặc tải lên Colab hay Kaggle.
2. Chọn **Run All** với cấu hình mặc định. Kết quả mong đợi là `Planned jobs: 16` (bốn đề × bốn mô hình). Chế độ xem trước không gọi HTTP, không sinh câu trả lời và không ghi CSV.
3. Để thử suy luận trực tiếp lần đầu, dùng **ví dụ một tác vụ** ở mục 1 của notebook. Chọn mô hình đã bật trên gateway riêng ở chế độ `modal`. Chạy trực tiếp có thể phát sinh phí GPU.

Đặt `DISPLAY_LANGUAGE` thành `vi` hoặc `en` để đổi ngôn ngữ thông báo. Mục 3–7 hướng dẫn thông tin xác thực, giới hạn chờ, xuất CSV và khôi phục. Để tra cứu chỉ qua GET, dùng `RUN_MODE = "lookup"` cùng `SAVED_REQUEST_ID` và `SAVED_MODEL_ID`. Giữ `COMPARISON_RUN_ID` khi khôi phục cùng một lần thử.

Xem [kết quả so sánh bốn model GPU](docs/BENCHMARK.vi.md) để biết số liệu thực nghiệm và phạm vi đo. Chế độ xem trước mặc định không tạo kết quả mới.

## Danh mục model

| Model ID | Nguồn trọng số | Lượng tử hóa | Runtime |
|---|---|---|---|
| `qwen3p8_flash_next` | [Unsloth Qwen3.8-Flash-Next GGUF](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF) | `UD-IQ4_XS` | Strata |
| `ornith_1_5_35b_a3b` | [Ornith-1.5-35B-A3B GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF) | `Q8_0` | llama.cpp |
| `nanbeige4_3_33b` | [Nanbeige4.3-33B GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF) | `Q8_0` | llama.cpp |
| `muse_glimmer_30b` | [Muse-Glimmer-30B GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF) | `Q8_0` | llama.cpp |

## Triển khai GPU riêng

Chỉ bật các mô hình cần dùng. Trọng số cố định theo revision của cả bốn mô hình chiếm khoảng **196,28 GB** trên đĩa, chưa gồm runtime, bộ nhớ đệm và tệp tạm. Xem [hướng dẫn triển khai](docs/DEPLOYMENT.vi.md#triển-khai-gpu-riêng) để cấu hình Modal, PostgreSQL dùng chung và Redis cho gateway.

Chế độ CPU mock mặc định cung cấp ba model ID. Ở chế độ `modal`, `GET /v1/models` công khai phản ánh `LLM_TEXT_ENABLED_MODELS`. Endpoint chi tiết mô hình yêu cầu Bearer token và trả về cấu hình. Xem [phạm vi kiểm chứng](docs/VALIDATION.vi.md) để biết phạm vi kiểm tra chức năng trên L40S riêng.

## API và vận hành

- Cả bốn mô hình GPU hỗ trợ `purpose=general_chat` với `response_format.type=text`. Riêng Nanbeige Q8 hỗ trợ thêm JSON-schema `finance_query_plan_v1` và streaming SSE trước khi kết quả cuối được xác nhận. Ba cấu hình GPU còn lại gửi SSE sau khi tác vụ hoàn tất. [Hợp đồng API](docs/API_CONTRACT.vi.md)
- `POST /v1/jobs/benchmarks` và cấu hình riêng theo mô hình qua `model_configs` chạy trên CPU mock. Chế độ GPU trả HTTP 422. Notebook gửi từng tác vụ sinh văn bản để so sánh GPU. [Hướng dẫn đo hiệu năng](docs/BENCHMARK.vi.md)
- Với tích hợp tài chính tùy chọn, Rails kiểm tra quyền workspace, đối chiếu Tag và `effective_confirmed`, thực thi bộ lọc ActiveRecord và tính tiền bằng BigDecimal. Gateway đề xuất kế hoạch truy vấn. [Kế hoạch truy vấn tài chính](docs/FINANCE_QUERY_PLANS.vi.md)
- Gateway trên Modal dùng chung Redis để giới hạn yêu cầu công khai và tạm khóa nguồn truy cập. Cơ sở dữ liệu lưu kết quả và số liệu suy luận. Mô hình có thể lặp lại văn bản trong yêu cầu. [Bảo mật](docs/SECURITY.vi.md) · [Vận hành](docs/OPERATIONS.vi.md)

## Tài liệu

[Mục lục tài liệu](docs/README.vi.md) · [Kiến trúc](docs/ARCHITECTURE.vi.md) · [Tích hợp ứng dụng](docs/CLIENT_INTEGRATION.vi.md) · [Kết quả kiểm chứng](docs/VALIDATION.vi.md) · [Ghi chú phát hành](RELEASE_NOTES.vi.md)

CircleCI chạy kiểm thử tự động. Badge CI cho biết nhà cung cấp. Badge phiên bản là giá trị tĩnh được đối chiếu với `VERSION` và `pyproject.toml`. Xem [chỉ mục kiểm chứng](docs/VALIDATION.vi.md) để tìm kết quả theo commit.

Mã nguồn theo MIT. Trọng số và runtime có [điều khoản riêng](MODEL_LICENSE.vi.md).
