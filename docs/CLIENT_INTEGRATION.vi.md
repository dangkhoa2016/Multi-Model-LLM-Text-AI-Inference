# Tích hợp client — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](CLIENT_INTEGRATION.md) | **Tiếng Việt**


Ứng dụng gọi **gateway tự triển khai** bằng HTTPS (trừ localhost). Không đặt token owner/client trong JavaScript phía trình duyệt, notebook công khai hoặc HTML. Mỗi backend được tin cậy có thể dùng Bearer token riêng, được map vào client ID ổn định bằng SHA-256 digest trong cấu hình riêng tư.

## Gửi, khôi phục và theo dõi job

1. Tạo UUIDv4 `request_id` và `Idempotency-Key` ổn định cho cùng một yêu cầu. Chọn model/alias có cấu hình; chỉ gửi dữ liệu đã được cho phép và giảm thiểu thông tin nhạy cảm.
2. Server Rails/client đáng tin cậy gọi `POST /v1/jobs/generations` hoặc benchmark có `opt_in=true`. HTTP 202 trả `job_id`, `status` và header `Location`. CPU mock có thể hoàn thành ngay nhưng **không phải suy luận AI thật**.
3. Nếu mất phản hồi POST, trước hết gọi **GET `/v1/jobs/by-request/{request_id}`**. Gửi lại đúng payload và key sẽ nhận lại job cũ, không dispatch thêm. Đổi nội dung với key cũ trả 409.
4. Poll **GET `/v1/jobs/{job_id}`** bằng token của **đúng client sở hữu**; tôn trọng 429/`Retry-After`. Polling job đã xác thực **không có quota theo phút trên PostgreSQL do ứng dụng đặt**. Dùng chu kỳ hợp lý/backoff khi job chưa terminal, dừng khi kết thúc hoặc outcome chưa rõ, và tôn trọng HTTP 429/`Retry-After` do cơ chế bảo vệ riêng (như khóa peer vì token sai). Owner token không vượt được phân quyền job client khác.
5. Chỉ retry thủ công **run CPU mới nhất đã thất bại xác định (`failed`)** bằng **POST `/v1/jobs/{job_id}/runs/{run_id}/retry`** với Bearer của đúng client sở hữu. Ứng dụng hiện **không áp giới hạn số attempt retry**: `LLM_TEXT_MAX_RETRY_ATTEMPTS` là biến legacy, không chặn retry CPU. GPU mode riêng trả HTTP 409 trên retry route này. Tuyệt đối không tự retry `dispatch_uncertain`/`execution_uncertain`; phải dùng quy trình reconciliation dành cho operator.

## Tích hợp Rails và dữ liệu tài chính

Rails kiểm soát quyền user/workspace và truy xuất giao dịch. Mọi `finance_query_plan_v1`/`finance_report_plan_v1` do LLM đề xuất phải được Rails validate lần nữa, kiểm tra Tag thuộc workspace và chỉ dùng truy vấn ActiveRecord allowlist. Tiền và tổng hợp tính bằng Rails/BigDecimal, chỉ dựa trên giao dịch confirmed/effective. Không chạy SQL/Ruby/tool call do model sinh ra. Không trao credential Rails hoặc database ledger cho model.

## Cấu hình an toàn

Giữ riêng token owner và từng client. Rotate client bằng stage/finalize để chuyển đổi token có kiểm soát; thay owner token có thể gián đoạn requests. Xem [Xoay vòng token](TOKEN_ROTATION.vi.md) và [Bảo mật](SECURITY.vi.md). `/health` và `/v1/models` chỉ là public metadata; chi tiết model và jobs/operations luôn yêu cầu Bearer.

## OpenCode CLI và Chat Completions cho văn bản

Endpoint `POST /v1/chat/completions` xác thực Bearer và chuyển yêu cầu văn bản thành job bền vững như API job hiện có. Endpoint nhận chuỗi hoặc các phần văn bản, một câu trả lời, `temperature`, `top_p`, `max_tokens` hoặc `max_completion_tokens`, và `stop`. Tool calling, nội dung đa phương thức và đầu ra có cấu trúc trả HTTP 422. Với `stream: true`, CPU mock và các model GPU khác gửi SSE dạng đệm **sau khi job hoàn tất**. Riêng Nanbeige có thể truyền văn bản tạm thời qua relay PostgreSQL trong cấu hình GPU riêng đã kiểm chứng; `[DONE]` chỉ được gửi sau khi commit bền vững. Đây không phải cam kết truyền từng token hoặc đo TTFT cho mọi model. Xem [triển khai](DEPLOYMENT.vi.md) để cấu hình relay. Schema tài chính đăng ký của Nanbeige thuộc API job, không thuộc Chat Completions.

Với **OpenCode CLI 1.19.6**, giữ gateway chạy cục bộ ở chế độ mock. Đặt `LLM_TEXT_OPENCODE_TOKEN` trong tiến trình CLI bằng Bearer token hợp lệ của gateway. Dùng `opencode.json` mẫu trong thư mục thử nghiệm.

```json
{
  "$schema": "https://opencode.ai/config.json",
  "model": "llmtext/ornith_1_5_35b_a3b",
  "small_model": "llmtext/ornith_1_5_35b_a3b",
  "permission": "deny",
  "provider": {
    "llmtext": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "LLM Text Gateway",
      "options": {
        "baseURL": "http://127.0.0.1:8000/v1",
        "apiKey": "{env:LLM_TEXT_OPENCODE_TOKEN}"
      },
      "models": {
        "ornith_1_5_35b_a3b": {
          "name": "Ornith Q8_0",
          "tool_call": false
        }
      }
    }
  }
}
```

Chạy `opencode --pure run 'Return a short greeting.'`. Lần kiểm thử cục bộ bằng 1.19.6 đã nhận phản hồi CPU mock có nhãn qua SSE. Với gateway GPU riêng, dùng URL HTTPS, token của client và ID model đang bật. Phép thử CLI chỉ xác nhận giao thức trên CPU. OpenCode trên GPU thật và thực thi tool của agent cần nghiệm thu riêng. Xem [tài liệu provider của OpenCode](https://opencode.ai/docs/providers/) để đối chiếu cấu hình theo phiên bản CLI.

Khi gọi từ chương trình, dùng một `Idempotency-Key` duy nhất cho mỗi lượt dự định gửi và dùng lại key với cùng payload khi cần phục hồi. Đọc job cũ theo `Location` hoặc `X-Request-ID` trong phản hồi. HTTP 504 cho biết hết thời gian chờ mặc định 240 giây (có thể đặt từ 10 đến 240 giây; submit, dispatch và polling); thao tác đã bắt đầu có thể vẫn hoàn tất, còn HTTP 409 với mã `job_uncertain` cho biết kết quả từ worker chưa rõ. Trong cả hai trường hợp, job có thể vẫn chạy. Hãy tra cứu trước khi gửi việc mới. Gửi lại request thiếu key sẽ tạo job mới. Dùng API job trực tiếp khi cần chủ động tra cứu hoặc chờ lâu hơn.

<!-- local-quickstart-recipes -->

## Chạy thử với curl

Nếu chưa clone repository, chạy `git clone --branch v1.0.0 https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference.git`, rồi chạy `cd Multi-Model-LLM-Text-AI-Inference`. Từ thư mục gốc của mã nguồn đã checkout, dùng Bash, Python 3.11+ và curl từ phiên bản 7.76.0 (để hỗ trợ tùy chọn `--fail-with-body`). Gateway dùng SQLite và chạy mô phỏng trên CPU. Bước cài gói có thể cần Internet. Các request chạy trên localhost.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .

(
  set -e
  export LLM_TEXT_MODE=mock
  export LLM_TEXT_DATABASE_URL='sqlite:///./llm_text_local.sqlite3'
  export LLM_TEXT_API_BEARER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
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
  post_status=0
  curl --fail-with-body -sS --max-time 15 -w '\nPOST HTTP %{http_code}\n' \
    -X POST "$API_BASE/v1/jobs/generations" \
    -H "Authorization: Bearer $LLM_TEXT_API_BEARER_TOKEN" \
    -H 'Content-Type: application/json' \
    -H "Idempotency-Key: $IDEMPOTENCY_KEY" \
    --data "{\"request_id\":\"$REQUEST_ID\",\"model\":\"ornith_1_5_35b_a3b\",\"purpose\":\"general_chat\",\"messages\":[{\"role\":\"user\",\"content\":\"Xin chào\"}]}" || post_status=$?
  if [ "$post_status" -eq 22 ]; then
    exit "$post_status"  # Lỗi HTTP do gateway trả về.
  elif [ "$post_status" -ne 0 ]; then
    printf 'POST lỗi truyền tải (curl %s). Tra cứu request %s qua GET.\n' \
      "$post_status" "$REQUEST_ID" >&2
  fi
  curl --fail-with-body -sS --max-time 15 -w '\nGET HTTP %{http_code}\n' \
    "$API_BASE/v1/jobs/by-request/$REQUEST_ID" \
    -H "Authorization: Bearer $LLM_TEXT_API_BEARER_TOKEN"
)
```

Kết quả mong đợi gồm POST `202`, GET `200`, cùng `job_id`, trạng thái `completed` và `result.synthetic=true`. Mỗi job mới dùng request ID và idempotency key mới. Gửi lại đúng payload và key trả `200` với job đã có. Nếu curl mất phản hồi POST, script dùng cùng token và request ID để tra cứu qua GET trước khi dừng gateway.

## Chat Completions tương thích OpenAI cho văn bản

Sau khi cài môi trường ảo ở quickstart phía trên, chạy ví dụ CPU mock độc lập này. Ví dụ khởi động gateway cục bộ tạm thời, gửi cùng yêu cầu văn bản hai lần với key ổn định và kiểm tra hai phản hồi cùng trỏ đến một job. Gateway và dữ liệu SQLite thử nghiệm được dọn khi kết thúc.

```bash
(
  set -e
  source .venv/bin/activate
  workdir="$(mktemp -d)"
  export LLM_TEXT_MODE=mock
  export LLM_TEXT_DATABASE_URL="sqlite:///$workdir/chat.sqlite3"
  export LLM_TEXT_API_BEARER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  API_BASE='http://127.0.0.1:8000'
  if curl -s --max-time 1 -o /dev/null "$API_BASE/health"; then
    echo 'Cổng 8000 đang được sử dụng.' >&2
    rmdir "$workdir"
    exit 1
  fi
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
  CHAT_PAYLOAD='{"model":"ornith_1_5_35b_a3b","messages":[{"role":"user","content":"Xin chào"}],"stream":false}'
  chat_request() {
    curl --fail-with-body -sS --max-time 15 \
      -D "$workdir/$1.headers" -o "$workdir/$1.json" -w 'CHAT HTTP %{http_code}\n' \
      -X POST "$API_BASE/v1/chat/completions" \
      -H "Authorization: Bearer $LLM_TEXT_API_BEARER_TOKEN" \
      -H 'Content-Type: application/json' \
      -H "Idempotency-Key: $CHAT_IDEMPOTENCY_KEY" --data "$CHAT_PAYLOAD"
  }
  chat_request first
  cat "$workdir/first.json"
  printf '\n'
  chat_request replay
  python -c '
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
a, b = [json.loads((p / (n + ".json")).read_text()) for n in ("first", "replay")]
headers = [dict((line.split(":", 1)[0].lower(), line.split(":", 1)[1].strip())
                for line in (p / (n + ".headers")).read_text().splitlines() if ":" in line)
           for n in ("first", "replay")]
assert a["object"] == b["object"] == "chat.completion"
assert a["id"] == b["id"]
assert a["choices"][0]["message"]["content"].strip()
assert headers[0]["location"] == headers[1]["location"]
assert headers[0]["x-request-id"] == headers[1]["x-request-id"]
assert headers[0]["x-llm-text-mock"] == headers[1]["x-llm-text-mock"] == "true"
print("CHAT REPLAY PASS")' "$workdir"
)
```

Kết quả mong đợi: hai phản hồi HTTP 200, câu trả lời mock và CHAT REPLAY PASS. Khi sử dụng thật, giữ cùng idempotency key, payload và danh tính client khi phục hồi; tra cứu job gốc theo Location hoặc X-Request-ID. Không tạo key mới chỉ vì mất phản hồi. Ví dụ dùng dữ liệu thử nghiệm tạm thời; khi cần phục hồi thực tế phải giữ gateway và database. Trong ví dụ CPU mock này, stream: true trả SSE dạng đệm sau khi job hoàn tất. Không hỗ trợ tool calling hoặc đầu ra có cấu trúc native. Xem [cấu hình OpenCode, kiểm thử CPU mock và phục hồi](#opencode-cli-và-chat-completions-cho-văn-bản).
