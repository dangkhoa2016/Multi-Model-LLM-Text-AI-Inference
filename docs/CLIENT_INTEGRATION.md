# Client integration — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](CLIENT_INTEGRATION.vi.md)


Clients must call the **self-hosted** FastAPI gateway using HTTPS outside localhost. Never place owner/client API credentials in browser JavaScript, public notebooks or front-end pages. Each trusted backend can have its own randomly generated Bearer token, associated with a stable client ID by its SHA-256 digest in the private configuration.

## Job submission and recovery

1. Create a UUIDv4 `request_id` and a unique, stable `Idempotency-Key`. Select a configured model or model alias. Prepare sanitized input; do not submit raw bank records unless expressly authorized.
2. `POST /v1/jobs/generations` (or opt-in benchmark) from a trusted server. HTTP 202 carries `job_id`, `status` and a `Location` header. The synchronous CPU mock often finishes before the response is returned; **mock output is never real AI inference**.
3. If the network drops the POST acknowledgment, use **GET `/v1/jobs/by-request/{request_id}`** before attempting another POST. Replaying the exact same payload and keys returns the same retained job without extra dispatch. Changed content under the same key returns 409.
4. Poll `GET /v1/jobs/{job_id}` with the **same client's credential**, respecting HTTP 429 and `Retry-After`. Authenticated job polling has **no application-imposed PostgreSQL per-client minute quota**. Use reasonable polling intervals/backoff for nonterminal jobs, stop for terminal or uncertain outcomes, and respect separate HTTP 429/`Retry-After` protections (such as bad-token peer lockout). The owner token does not bypass another client's job isolation.
5. A **latest confirmed-failed CPU-mode run** can be retried manually via **POST `/v1/jobs/{job_id}/runs/{run_id}/retry`**, using the owning client credential. The current implementation does **not** enforce a maximum retry attempt count: `LLM_TEXT_MAX_RETRY_ATTEMPTS` is a legacy configuration setting, not a CPU retry admission limit. Private GPU mode returns HTTP 409 on this retry route. Never automatically retry `dispatch_uncertain` or `execution_uncertain`; use the operator reconciliation procedure instead.

## Rails finance integration

Rails validates the caller's user/workspace authorization and retrieves financial records itself. Any LLM-generated `finance_query_plan_v1` or `finance_report_plan_v1` needs a second Rails-side schema validation, Tag membership check and allowlisted ActiveRecord query. Calculate totals with Rails/BigDecimal; use only confirmed/effective transactions. Do not let model text execute SQL, Ruby or a tool call. The model should not directly access Rails credentials or the ledger database.

## Safe deployment configuration

Keep separate owner and per-client credentials. Rotate client digests with an overlapping stage/finalize window; a change to the owner's credential may interrupt clients. Use [Token rotation](TOKEN_ROTATION.md) and [Security](SECURITY.md). `/health` and `/v1/models` are public metadata only; model details and all job/operations routes require valid Bearer credentials.

## OpenCode CLI and text Chat Completions

The Bearer-authenticated `POST /v1/chat/completions` endpoint translates text requests into the same durable generation jobs used by the job API. It accepts text strings or text parts, one completion, `temperature`, `top_p`, `max_tokens` or `max_completion_tokens`, and `stop`. Tool calling, multimodal messages and structured output return HTTP 422. With `stream: true`, CPU mock and the other GPU models send buffered SSE **after the job finishes**. Nanbeige can additionally deliver provisional text through the PostgreSQL relay in a qualified private GPU configuration; `[DONE]` follows the durable commit. This does not imply universal per-token delivery or TTFT measurement. See [deployment](DEPLOYMENT.md) for relay configuration. Nanbeige’s registered finance schema belongs to the job API, not Chat Completions.

For **OpenCode CLI 1.19.6**, keep the gateway running locally in mock mode and set `LLM_TEXT_OPENCODE_TOKEN` in the CLI process to a valid gateway Bearer token. Use this example `opencode.json` in a scratch project.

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

Run `opencode --pure run 'Return a short greeting.'`. The local 1.19.6 smoke received the labeled CPU mock response through SSE. For a private GPU gateway, use its HTTPS URL, a client token and its active model ID. The CLI smoke validates the protocol on CPU. OpenCode against a live GPU and agent tool execution require separate acceptance. See [OpenCode’s provider documentation](https://opencode.ai/docs/providers/) for the configuration schema of your CLI version.

For programmatic calls, send a unique, stable `Idempotency-Key` for each intended completion and reuse it with the same payload for recovery. Use `Location` or `X-Request-ID` from the response to read the original job. HTTP 504 means the gateway wait budget (default 240 seconds, configurable from 10 to 240 seconds; submission, dispatch and polling) expired; started blocking work may still finish, and HTTP 409 with code `job_uncertain` means the worker outcome is unresolved. Both can leave a job running. Check it before sending new work. A request without a key creates a new job on retry. Use the job API directly when explicit recovery or a longer wait is important.

<!-- local-quickstart-recipes -->

## Quickstart with curl

If you have not cloned the repository, use `git clone --branch v1.0.0 https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference.git`, then `cd Multi-Model-LLM-Text-AI-Inference`. At the checkout root, use Bash, Python 3.11+ and curl 7.76.0 or newer (required for `--fail-with-body`). This starts a local SQLite-backed CPU mock. Installing the package can require internet access. Requests stay on localhost.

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
    printf '%s\n' 'Port 8000 is already in use.' >&2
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
    --data "{\"request_id\":\"$REQUEST_ID\",\"model\":\"ornith_1_5_35b_a3b\",\"purpose\":\"general_chat\",\"messages\":[{\"role\":\"user\",\"content\":\"Hello\"}]}" || post_status=$?
  if [ "$post_status" -eq 22 ]; then
    exit "$post_status"  # The gateway returned an HTTP error.
  elif [ "$post_status" -ne 0 ]; then
    printf 'POST transport failed (curl %s). Looking up request %s by GET.\n' \
      "$post_status" "$REQUEST_ID" >&2
  fi
  curl --fail-with-body -sS --max-time 15 -w '\nGET HTTP %{http_code}\n' \
    "$API_BASE/v1/jobs/by-request/$REQUEST_ID" \
    -H "Authorization: Bearer $LLM_TEXT_API_BEARER_TOKEN"
)
```

Expect POST `202` and GET `200` with the same `job_id`, `status=completed` and `result.synthetic=true`. Use a fresh request ID and idempotency key for a new job. An identical replay returns `200` with the existing job. If curl loses the POST response, the script looks up the job by GET with the same token and request ID before stopping the gateway.

## OpenAI-compatible text Chat Completions

After installing the virtual environment in the preceding quickstart, run this self-contained CPU mock example. It starts a temporary local gateway, sends the same text request twice using a stable key and checks that both responses identify the same job. The temporary SQLite test data and gateway are cleaned up on exit.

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
    echo 'Port 8000 is already in use.' >&2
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
  CHAT_PAYLOAD='{"model":"ornith_1_5_35b_a3b","messages":[{"role":"user","content":"Hello"}],"stream":false}'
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

Expect two HTTP 200 responses, the mock completion and CHAT REPLAY PASS. For real use, retain the same idempotency key, payload and client identity across a recovery attempt; use Location or X-Request-ID to look up the original job. Do not generate a new key just because a response was lost. The example uses disposable local test data; retain the gateway and database for real recovery. In this CPU mock example, setting stream: true returns buffered SSE after the durable job completes. Tool calls and native structured output are not supported. See [OpenCode configuration, CPU mock smoke test and recovery](#opencode-cli-and-text-chat-completions).
