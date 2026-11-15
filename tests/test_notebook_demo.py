"""Check the GPU API notebook against HTTP fixtures without spending GPU time."""
from __future__ import annotations

import json
import socket
from datetime import datetime, timedelta, timezone
from email.message import Message
from email.utils import format_datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from uuid import UUID

import pytest
from nbformat.validator import iter_validate


NOTEBOOK = Path(__file__).resolve().parents[1] / "notebooks/gpu_api_comparison.ipynb"


@pytest.fixture
def notebook_scope(monkeypatch):
    def no_network(*args, **kwargs):
        pytest.fail("Notebook opened a network socket during an offline test")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    assert not list(iter_validate(notebook))
    scope = {"__name__": "__main__"}
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            exec(compile("".join(cell["source"]), cell["id"], "exec"), scope)
    return scope


@pytest.fixture
def example(notebook_scope):
    scope = notebook_scope
    case = scope["CASES"][0]
    target = {**scope["TARGETS"][0], "base_url": "https://example.invalid",
              "_token": "offline-test-credential"}

    def response(request_id):
        return {
            "request_id": request_id,
            "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16",
            "kind": "generation",
            "status": "completed",
            "model_used": target["model_id"],
            "mock": False,
            "result": {"type": "text", "text": "Fixture answer"},
        }

    return scope, case, target, response


def test_markdown_has_separate_language_labels():
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    for cell in notebook["cells"]:
        if cell["cell_type"] != "markdown":
            continue
        lines = "".join(cell["source"]).splitlines()
        assert "**English:**" in lines and "**Tiếng Việt:**" in lines, cell["id"]
        for line in lines:
            if line.startswith("**English:") or line.startswith("**Tiếng Việt:"):
                assert line in {"**English:**", "**Tiếng Việt:**"}, cell["id"]
            assert not line.startswith(("**EN:", "**VI:", "**EN/VI")), cell["id"]


def test_preview_has_no_results(notebook_scope):
    assert notebook_scope["RUN_LIVE_INFERENCE"] is False
    assert notebook_scope["results"] == []
    assert notebook_scope["REQUEST_LEDGER"] == {}


def test_batch_can_submit_without_local_quota(notebook_scope):
    scope = notebook_scope
    target = {**scope["TARGETS"][0], "base_url": "https://example.invalid"}
    scope["_preflight"] = lambda targets: targets
    calls = []
    scope["_run_generation"] = lambda case, target, *, retry_cutoff=None: calls.append(case["id"]) or {"case": case["id"], "model": target["model_id"], "status": "completed"}
    scope["MAX_OUTPUT_TOKENS"] = 5000
    result = scope["_run_batch"](scope["CASES"][:2], [target])
    assert len(result) == 2 and len(calls) == 2

def test_missing_gpu_mode_fails_before_network(notebook_scope):
    scope = notebook_scope
    muse = {**scope["TARGETS"][3], "base_url": "https://example.invalid", "expected_mode": ""}
    with pytest.raises(ValueError, match="A qualified GPU mode"):
        scope["_preflight"]([muse])


def test_live_batch_uses_gpu_gateway_contract(example, monkeypatch):
    scope, case, target, response = example
    calls = []
    monkeypatch.setenv(target["token_env"], "test-bearer")

    def request_json(prepared, method, path, payload=None, **kwargs):
        calls.append((method, path))
        if path == "/health":
            return 200, {"status": "ok", "mode": target["expected_mode"]}
        assert prepared["_token"] == "test-bearer"
        if method == "GET":
            return 200, {"model_id": target["model_id"]}
        assert kwargs["key"]
        assert payload["model"] == target["model_id"]
        return 202, response(payload["request_id"])

    scope["_request_json"] = request_json
    rows = scope["_run_batch"]([case], [target])
    assert [row["status"] for row in rows] == ["completed"]
    assert calls == [
        ("GET", "/health"),
        ("GET", "/v1/models/" + target["model_id"]),
        ("POST", "/v1/jobs/generations"),
    ]


def test_client_credential_change_creates_distinct_cached_request(example):
    scope, case, target, _ = example
    calls = []

    def request_json(current, method, path, payload=None, **kwargs):
        if method != "POST":
            pytest.fail("A completed mock response should not require polling")
        calls.append((current["_token"], payload["request_id"], kwargs["key"]))
        return 202, {
            "request_id": payload["request_id"], "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16",
            "status": "completed", "kind": "generation", "model_used": current["model_id"],
            "mock": False, "result": {"type": "text",
                                    "text": "Answer of " + current["_token"]},
        }

    scope["_request_json"] = request_json
    client_a = {**target, "_token": "private-client-a-credential"}
    client_b = {**target, "_token": "private-client-b-credential"}
    a = scope["_run_generation"](case, client_a)
    b = scope["_run_generation"](case, client_b)
    assert a["answer"] == "Answer of private-client-a-credential"
    assert b["answer"] == "Answer of private-client-b-credential"
    assert a["request_id"] != b["request_id"]
    assert calls[0][1:] != calls[1][1:]
    assert len(calls) == len(scope["REQUEST_LEDGER"]) == 2
    assert scope["_run_generation"](case, client_a)["request_id"] == a["request_id"]
    assert scope["_run_generation"](case, client_b)["request_id"] == b["request_id"]
    assert len(calls) == 2
    ledger_repr = repr(tuple(scope["REQUEST_LEDGER"].keys()))
    assert "private-client-a-credential" not in ledger_repr
    assert "private-client-b-credential" not in ledger_repr


def test_request_key_requires_authenticated_credential(example):
    scope, case, target, _ = example
    with pytest.raises(ValueError, match="Preflight must authenticate"):
        scope["_job_key"](case, {k: v for k, v in target.items() if k != "_token"})


def test_vietnamese_case_is_available_but_not_live_by_default(notebook_scope):
    scope = notebook_scope
    ids = [case["id"] for case in scope["CASES"]]
    assert len(ids) == 5
    assert "vietnamese" in ids
    assert "vietnamese" not in scope["SELECTED_CASES"]
    text = next(case["prompt"] for case in scope["CASES"] if case["id"] == "vietnamese")
    assert "tiếng Việt" in text
    assert scope["RUN_LIVE_INFERENCE"] is False


def test_http_504_recovers_same_request_without_another_post(example):
    scope, case, target, response = example
    calls = []
    request_id = None

    def request_json(target, method, path, payload=None, **kwargs):
        nonlocal request_id
        calls.append(method)
        if method == "POST":
            request_id = payload["request_id"]
            return 504, {}
        assert path.endswith("/" + request_id)
        return (404, {}) if len(calls) == 2 else (200, response(request_id))

    scope["_request_json"] = request_json
    scope["POLL_INTERVAL_SECONDS"] = 0.001  # Tiny positive interval; no artificial minimum.
    row = scope["_run_generation"](case, target)
    assert row["status"] == "completed"
    assert row["request_id"] == request_id
    assert scope["_run_generation"](case, target)["request_id"] == request_id
    assert calls == ["POST", "GET", "GET"]


def test_unresolved_job_keeps_request_id_and_resumes_only_with_get(example):
    scope, case, target, response = example
    calls = []
    request_id = None

    def request_json(target, method, path, payload=None, **kwargs):
        nonlocal request_id
        calls.append(method)
        if method == "POST":
            request_id = payload["request_id"]
            raise TimeoutError
        assert path.endswith("/" + request_id)
        return (401, {}) if len(calls) == 2 else (200, response(request_id))

    scope["_request_json"] = request_json
    pending = scope["_run_generation"](case, target)
    assert pending["status"] == "UNRESOLVED"
    assert str(UUID(pending["request_id"])) == request_id
    recovered = scope["_run_generation"](case, target)
    assert recovered["status"] == "completed"
    assert recovered["request_id"] == request_id
    assert calls == ["POST", "GET", "GET"]


@pytest.mark.parametrize(("header", "expected"), [
    ("12", {"retry_after_s": 12}),
    ("invalid", {}),
])
def test_http_rate_limit_preserves_only_valid_retry_after(example, monkeypatch, header, expected):
    scope, _, target, _ = example
    headers = Message()
    headers["Retry-After"] = header
    body = BytesIO(b'{"detail": "Not included in notebook output"}')

    def open_response(req, *, timeout):
        raise HTTPError(req.full_url, 429, "Too Many Requests", headers, body)

    monkeypatch.setattr(scope["_OPENER"], "open", open_response)
    assert scope["_request_json"](target, "GET", "/health") == (429, expected)
    assert body.closed


@pytest.mark.parametrize(("seconds_from_now", "expected_range"), [
    (90, (87, 90)), (-120, (0, 0)),
])
def test_retry_after_http_date_is_a_valid_delay(
    example, monkeypatch, seconds_from_now, expected_range,
):
    """RFC 9110 HTTP-date must not become an untimed 429."""
    scope, _, target, _ = example
    headers = Message()
    headers["Retry-After"] = format_datetime(
        datetime.now(timezone.utc) + timedelta(seconds=seconds_from_now),
        usegmt=True,
    )
    body = BytesIO(b'{"detail": "private details omitted"}')
    def open_response(req, *, timeout):
        raise HTTPError(req.full_url, 429, "Too Many Requests", headers, body)
    monkeypatch.setattr(scope["_OPENER"], "open", open_response)
    status, result = scope["_request_json"](target, "GET", "/health")
    assert status == 429
    assert expected_range[0] <= result["retry_after_s"] <= expected_range[1]
    assert body.closed


def test_submission_rate_limit_allows_explicit_retry_after_delay(example):
    scope, case, target, response = example
    calls = []
    clock = SimpleNamespace(now=0)
    scope["time"] = SimpleNamespace(perf_counter=lambda: clock.now)

    def request_json(target, method, path, payload, **kwargs):
        assert method == "POST"
        calls.append((payload["request_id"], kwargs["key"]))
        if len(calls) == 1:
            return 429, {"retry_after_s": 20}
        return 202, response(payload["request_id"])

    scope["_request_json"] = request_json
    row = scope["_run_generation"](case, target)
    assert row["status"] == "HTTP_429"
    assert row["error"] == "POST HTTP 429 (Retry-After: 20 s)"
    clock.now = 19
    assert scope["_run_generation"](case, target) == row
    assert len(calls) == 1
    clock.now = 20
    recovered = scope["_run_generation"](case, target)
    assert recovered["status"] == "completed"
    assert scope["_run_generation"](case, target) == recovered
    assert len(calls) == 2
    assert calls[0] == calls[1]
    assert calls[0][0] == row["request_id"]


def test_rejected_post_retry_never_checks_local_quota(example):
    scope, case, target, _ = example
    clock = SimpleNamespace(now=0)
    scope["time"] = SimpleNamespace(perf_counter=lambda: clock.now)
    calls = []
    def request_json(*args, **kwargs):
        calls.append(args[1])
        return 429, {"retry_after_s": 20}
    scope["_request_json"] = request_json
    scope["_preflight"] = lambda targets: targets
    rejected = scope["_run_generation"](case, target)
    clock.now = 19
    assert scope["_run_batch"]([case], [target]) == [rejected]
    assert calls == ["POST"]
    clock.now = 20
    assert scope["_run_batch"]([case], [target])[0]["status"] == "HTTP_429"
    assert calls == ["POST", "POST"]

def test_lost_response_from_retried_submission_uses_get(example):
    scope, case, target, response = example
    calls = []
    identifiers = []
    clock = SimpleNamespace(now=0)
    scope["time"] = SimpleNamespace(perf_counter=lambda: clock.now)

    def request_json(target, method, path, payload=None, **kwargs):
        calls.append(method)
        if method == "POST":
            identifiers.append((payload["request_id"], kwargs["key"]))
            if len(identifiers) == 1:
                return 429, {"retry_after_s": 20}
            raise TimeoutError
        request_id = identifiers[0][0]
        assert path == "/v1/jobs/by-request/" + request_id
        return 200, response(request_id)

    scope["_request_json"] = request_json
    assert scope["_run_generation"](case, target)["status"] == "HTTP_429"
    clock.now = 20
    assert scope["_run_generation"](case, target)["status"] == "completed"
    assert calls == ["POST", "POST", "GET"]
    assert identifiers[0] == identifiers[1]


@pytest.mark.parametrize(("poll_status", "headers", "sleeps", "timeouts", "final_status"), [
    (404, {}, [4, 1], [5, 1], "UNRESOLVED"),
    (429, {"retry_after_s": 6}, [], [5], "UNRESOLVED"),
    (429, {}, [], [5], "UNRESOLVED"),
    (429, {"retry_after_s": 4}, [4], [5, 1], "completed"),
])
def test_polling_respects_deadline_and_rate_limit(
    example, poll_status, headers, sleeps, timeouts, final_status,
):
    scope, case, target, response = example
    delays, polls, posts = [], [], []
    scope["time"] = SimpleNamespace(perf_counter=lambda: sum(delays), sleep=delays.append)
    scope["POLL_INTERVAL_SECONDS"] = 4
    scope["MAX_WAIT_SECONDS"] = 5

    def request_json(target, method, path, payload=None, *, timeout, **kwargs):
        if method == "POST":
            posts.append(payload["request_id"])
            return 202, {
                "request_id": posts[-1], "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16",
                "kind": "generation", "model_used": target["model_id"], "status": "queued",
            }
        assert method == "GET"
        assert path == "/v1/jobs/by-request/" + posts[0]
        polls.append(timeout)
        if final_status == "completed" and len(polls) == 2:
            return 200, response(posts[0])
        return poll_status, headers

    scope["_request_json"] = request_json
    row = scope["_run_generation"](case, target)
    assert row["status"] == final_status
    assert posts == [row["request_id"]]
    assert delays == sleeps
    assert polls == timeouts
    if poll_status == 404:
        assert row["error"].startswith("Polling timed out.")
    if poll_status == 429 and final_status == "UNRESOLVED":
        expected = "GET HTTP 429"
        if headers:
            expected += " (Retry-After: 6 s)"
        assert row["error"] == expected


@pytest.mark.parametrize("invalid", [
    {"model_used": "other_model"},
    {"mock": None},
    {"result": {"type": "text", "text": "Synthetic output", "synthetic": True}},
    {"result": {"type": "text", "text": "  "}},
    {"result": None},
])
def test_rejects_invalid_completed_result(example, invalid):
    scope, case, target, response = example

    def request_json(target, method, path, payload, **kwargs):
        assert method == "POST"
        return 202, {**response(payload["request_id"]), **invalid}

    scope["_request_json"] = request_json
    row = scope["_run_generation"](case, target)
    assert row["status"] == "INVALID_RESULT"
    assert row["answer"] is None


def test_result_table_displays_gpu_worker_measurements(example):
    scope, case, target, response = example
    job = response("fixture-request")
    job["metrics"] = {"observed_gpu_memory_mib": 16384, "worker_elapsed_seconds": 24.6}
    row = scope["_extract_record"](case, target, job["request_id"], job, 30, "")
    assert row["observed_gpu_memory_mib"] == 16384
    assert row["worker_elapsed_seconds"] == 24.6
    assert row["peak_gpu_memory_mib"] is None
    assert row["server_total_ms"] is None
    table = scope["_results_html"]([row])
    assert all(value in table for value in ("Observed GPU MiB", "16384", "Worker (s)", "24.60"))


def test_failed_job_displays_latest_matching_run_error(example):
    scope, case, target, _ = example
    model = target["model_id"]
    job = {"status": "failed", "runs": [
        {"model_used": model, "attempt": 2, "error_code": "GPU_STAGE_RESPONSE_PARSE"},
        {"model_used": model, "attempt": 1, "error_code": "OLDER_ATTEMPT"},
        {"model_used": "unrelated_model", "attempt": 3, "error_code": "OTHER_MODEL"},
    ]}
    row = scope["_extract_record"](case, target, "fixture-request", job, 30, "POST HTTP 504")
    assert "GPU_STAGE_RESPONSE_PARSE" in row["error"]
    assert "OLDER_ATTEMPT" not in row["error"]
    assert "OTHER_MODEL" not in row["error"]


def test_each_batch_can_export_metrics_without_overwriting(example, monkeypatch, tmp_path):
    scope, case, target, response = example
    job = response("fixture-request")
    job["metrics"] = {"observed_gpu_memory_mib": 16384, "worker_elapsed_seconds": 24.6}
    scope["results"] = [scope["_extract_record"](case, target, job["request_id"], job, 30, "")]
    scope["EXPORT_METRICS_CSV"] = True
    monkeypatch.chdir(tmp_path)
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cell = next(cell for cell in notebook["cells"] if cell["id"] == "gpu4-14")
    export = compile("".join(cell["source"]), cell["id"], "exec")
    for filename in ("batch-one.csv", "batch-two.csv"):
        scope["METRICS_CSV_PATH"] = filename
        exec(export, scope)
        content = (tmp_path / filename).read_text()
        assert "observed_gpu_memory_mib" in content and "worker_elapsed_seconds" in content
        assert "16384" in content and "24.6" in content
        assert "fixture-request" not in content and "Fixture answer" not in content
        with pytest.raises(FileExistsError):
            exec(export, scope)


def test_result_table_uses_bilingual_headers_without_changing_metrics_keys(example):
    scope, case, target, response = example
    job = response("fixture-request")
    row = scope["_extract_record"](case, target, job["request_id"], job, 1, "")
    table = scope["_results_html"]([row])
    for heading in ("Task / Đề bài", "Status / Trạng thái",
                    "Configured hardware / Phần cứng khai báo",
                    "Input tokens / Token đầu vào", "Output tokens / Token đầu ra",
                    "Observed GPU MiB / VRAM quan sát (MiB)", "Result / Kết quả"):
        assert heading in table
    assert "input_tokens" in row and "output_tokens" in row


def test_comparison_run_id_separates_cached_deployments(example):
    scope, case, target, response = example
    submitted = []

    def fake_request(_target, method, path, payload=None, **kwargs):
        assert method == "POST"
        submitted.append(payload["request_id"])
        return 202, response(payload["request_id"])

    scope["_request_json"] = fake_request
    initial_comparison_id = scope["COMPARISON_RUN_ID"]
    assert initial_comparison_id.startswith("comparison-")
    one = scope["_run_generation"](case, target)
    repeated = scope["_run_generation"](case, target)
    assert repeated["request_id"] == one["request_id"]
    assert len(submitted) == 1
    assert one["comparison_run_id"] == initial_comparison_id
    next_comparison_id = initial_comparison_id + "-next"
    scope["COMPARISON_RUN_ID"] = next_comparison_id
    different = scope["_run_generation"](case, {**target, "reference_weight_revision": "new"})
    assert len(submitted) == 2
    assert different["request_id"] != one["request_id"]
    assert different["comparison_run_id"] == next_comparison_id
    scope["COMPARISON_RUN_ID"] = initial_comparison_id
    assert scope["_run_generation"](case, target)["request_id"] == one["request_id"]
    assert len(submitted) == 2


@pytest.mark.parametrize("invalid", ["", "   ", None, 123])
def test_comparison_run_id_is_required_before_preflight(notebook_scope, invalid):
    scope = notebook_scope
    scope["COMPARISON_RUN_ID"] = invalid

    def should_not_preflight(targets):
        pytest.fail("Invalid comparison run ID reached the gateway preflight")

    scope["_preflight"] = should_not_preflight
    with pytest.raises(ValueError, match="COMPARISON_RUN_ID"):
        scope["_run_batch"](scope["selected_cases"], scope["selected_targets"])


def test_new_kernels_have_distinct_comparison_ids_and_rerun_keeps_operator_choice():
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    config = next(cell for cell in notebook["cells"] if cell["id"] == "gpu4-02")
    code = compile("".join(config["source"]), "gpu4-02", "exec")
    a, b = {"__name__": "__main__"}, {"__name__": "__main__"}
    exec(code, a)
    exec(code, b)
    assert a["COMPARISON_RUN_ID"].startswith("comparison-")
    assert b["COMPARISON_RUN_ID"].startswith("comparison-")
    assert a["COMPARISON_RUN_ID"] != b["COMPARISON_RUN_ID"]
    assert a["_LEDGER_HASH_KEY"] != b["_LEDGER_HASH_KEY"]
    a["COMPARISON_RUN_ID"] = "operator-selected-new-experiment"
    a["REQUEST_LEDGER"]["sentinel"] = {"request_id": "already-submitted"}
    a["APPROVED_UNTIMED_429_REQUEST_IDS"].add("previous-approval")
    old_key = a["_LEDGER_HASH_KEY"]
    exec(code, a)
    assert a["COMPARISON_RUN_ID"] == "operator-selected-new-experiment"
    assert a["REQUEST_LEDGER"]["sentinel"]["request_id"] == "already-submitted"
    assert a["_LEDGER_HASH_KEY"] == old_key
    assert a["APPROVED_UNTIMED_429_REQUEST_IDS"] == {"previous-approval"}


@pytest.mark.parametrize("retry_after", [{}, {"retry_after_s": None}])
def test_untimed_429_never_retries_without_manual_approval(example, retry_after):
    scope, case, target, _ = example
    calls = []

    def request_json(_target, method, path, payload=None, **kwargs):
        calls.append(method)
        return 429, retry_after

    scope["_request_json"] = request_json
    first = scope["_run_generation"](case, target)
    assert first["status"] == "HTTP_429"
    assert "APPROVED_UNTIMED_429_REQUEST_IDS" in first["error"]
    assert scope["_run_generation"](case, target) == first
    assert calls == ["POST"]
    assert scope["APPROVED_UNTIMED_429_REQUEST_IDS"] == set()


def test_manual_recovery_untimed_429_checks_get_before_post(example):
    scope, case, target, response = example
    methods, ids, keys = [], [], []

    def request_json(_target, method, path, payload=None, **kwargs):
        methods.append(method)
        if method == "GET":
            assert path == "/v1/jobs/by-request/" + ids[0]
            return 404, {}
        ids.append(payload["request_id"])
        keys.append(kwargs["key"])
        if len(ids) == 1:
            return 429, {}
        return 202, response(payload["request_id"])

    scope["_request_json"] = request_json
    refused = scope["_run_generation"](case, target)
    assert refused["status"] == "HTTP_429"
    scope["APPROVED_UNTIMED_429_REQUEST_IDS"].add(refused["request_id"])
    recovered = scope["_run_generation"](case, target)
    assert recovered["status"] == "completed"
    assert methods == ["POST", "GET", "POST"]
    assert len(set(ids)) == 1
    assert len(set(keys)) == 1
    assert scope["APPROVED_UNTIMED_429_REQUEST_IDS"] == set()
    assert scope["_run_generation"](case, target) == recovered
    assert len(methods) == 3


def test_manual_recovery_untimed_429_finds_existing_job_without_repost(example):
    scope, case, target, response = example
    methods = []
    initial_request = None

    def request_json(_target, method, path, payload=None, **kwargs):
        nonlocal initial_request
        methods.append(method)
        if method == "POST":
            initial_request = payload["request_id"]
            return 429, {}
        assert path.endswith(initial_request)
        return 200, response(initial_request)

    scope["_request_json"] = request_json
    refused = scope["_run_generation"](case, target)
    scope["APPROVED_UNTIMED_429_REQUEST_IDS"].add(refused["request_id"])
    recovered = scope["_run_generation"](case, target)
    assert recovered["status"] == "completed"
    assert recovered["request_id"] == refused["request_id"]
    assert methods == ["POST", "GET"]


@pytest.mark.parametrize("get_status,matched", [(429, True), (500, True), (200, False)])
def test_untimed_429_ambiguous_get_does_not_repost(example, get_status, matched):
    scope, case, target, response = example
    methods = []

    def request_json(_target, method, path, payload=None, **kwargs):
        methods.append(method)
        if method == "POST":
            return 429, {}
        if get_status == 200:
            job = response(path.rsplit("/", 1)[-1])
            if not matched:
                job["request_id"] = "other-request"
            return get_status, job
        return get_status, {}

    scope["_request_json"] = request_json
    row = scope["_run_generation"](case, target)
    scope["APPROVED_UNTIMED_429_REQUEST_IDS"].add(row["request_id"])
    assert scope["_run_generation"](case, target) == row
    assert methods == ["POST", "GET"]
    assert scope["APPROVED_UNTIMED_429_REQUEST_IDS"] == set()
    assert scope["_run_generation"](case, target) == row
    assert methods == ["POST", "GET"]


def test_untimed_429_get_transport_failure_does_not_repost(example):
    scope, case, target, _ = example
    methods = []

    def request_json(_target, method, path, payload=None, **kwargs):
        methods.append(method)
        if method == "POST":
            return 429, {}
        raise OSError("test-only connection failure")

    scope["_request_json"] = request_json
    row = scope["_run_generation"](case, target)
    scope["APPROVED_UNTIMED_429_REQUEST_IDS"].add(row["request_id"])
    assert scope["_run_generation"](case, target) == row
    assert methods == ["POST", "GET"]
    assert not scope["APPROVED_UNTIMED_429_REQUEST_IDS"]


def test_saved_request_lookup_disabled_and_no_outputs(notebook_scope):
    scope = notebook_scope
    assert scope["RUN_SAVED_REQUEST_LOOKUP"] is False
    assert scope["SAVED_REQUEST_ID"] == ""
    assert scope["SAVED_MODEL_ID"] == ""
    assert scope["REQUEST_LEDGER"] == {}
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    assert len(notebook["cells"]) == 18
    assert all(not cell.get("outputs") and cell.get("execution_count") is None
               for cell in notebook["cells"] if cell["cell_type"] == "code")


@pytest.mark.parametrize("response_status", [200, 401, 404, 429, 503])
def test_saved_request_lookup_never_submits_post(notebook_scope, response_status):
    from uuid import uuid4
    scope = notebook_scope
    request_id = str(uuid4())
    model_id = scope["TARGETS"][0]["model_id"]
    calls = []
    scope["_prepare_saved_lookup"] = lambda target: {
        **target, "base_url": "https://example.invalid", "_token": "original-private-token"
    }
    def request_json(target, method, path, payload=None, **kwargs):
        calls.append((method, path, payload))
        assert target["_token"] == "original-private-token"
        assert method == "GET" and payload is None
        assert path == "/v1/jobs/by-request/" + request_id
        if response_status == 200:
            return 200, {"request_id": request_id, "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16",
                         "kind": "generation", "model_used": model_id, "status": "running"}
        if response_status == 429:
            return 429, {"retry_after_s": 12}
        return response_status, {}
    scope["_request_json"] = request_json
    record = scope["_lookup_saved_request"](request_id, model_id)
    assert calls == [("GET", "/v1/jobs/by-request/" + request_id, None)]
    assert record["http_status"] == response_status
    if response_status == 200:
        assert record["status"] == "running" and record["job_id"] == "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16"
    else:
        assert record["status"] == "UNRESOLVED"
        assert "no new POST" in record["note"]
    assert scope["REQUEST_LEDGER"] == {}


def test_saved_request_lookup_rejects_invalid_identity_before_network(notebook_scope):
    scope = notebook_scope
    def no_preflight(target):
        pytest.fail("Invalid saved identity reached preflight")
    scope["_prepare_saved_lookup"] = no_preflight
    with pytest.raises(ValueError, match="UUIDv4"):
        scope["_lookup_saved_request"]("not-an-id", scope["TARGETS"][0]["model_id"])
    with pytest.raises(ValueError, match="SAVED_MODEL_ID"):
        scope["_lookup_saved_request"]("8b84d0a7-6504-4b87-8ac1-6bb1eab3e753", "unknown")


def test_saved_request_lookup_rejects_mismatched_response(notebook_scope):
    scope = notebook_scope
    request_id = "8b84d0a7-6504-4b87-8ac1-6bb1eab3e753"
    model_id = scope["TARGETS"][0]["model_id"]
    scope["_prepare_saved_lookup"] = lambda target: {
        **target, "base_url": "https://example.invalid", "_token": "original-token"
    }
    scope["_request_json"] = lambda *args, **kwargs: (
        200, {"request_id": request_id, "kind": "generation", "status": "completed", "model_used": "wrong-model"}
    )
    found = scope["_lookup_saved_request"](request_id, model_id)
    assert found["status"] == "INVALID_RESULT"
    assert "no new POST" in found["note"]


def test_saved_request_lookup_uses_original_token_and_get_only(notebook_scope):
    from uuid import uuid4
    scope = notebook_scope
    request_id = str(uuid4())
    target = {**scope["TARGETS"][0], "base_url": "https://example.invalid"}
    scope["TARGETS"] = [target]
    calls = []
    def request_json(target, method, path, payload=None, **kwargs):
        assert method == "GET" and payload is None
        calls.append(path)
        if path == "/health":
            return 200, {"status": "ok", "mode": target["expected_mode"]}
        if path.startswith("/v1/models/"):
            return 200, {"model_id": target["model_id"]}
        return 200, {"request_id": request_id, "status": "completed",
                     "kind": "generation", "model_used": target["model_id"], "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16"}
    scope["getpass"].getpass = lambda prompt: "offline-original-token-123456"
    scope["_request_json"] = request_json
    result = scope["_lookup_saved_request"](request_id, target["model_id"])
    assert result["status"] == "completed"
    assert calls == ["/v1/jobs/by-request/" + request_id]


def test_r8_run_all_both_modes_true_fails_before_any_network(monkeypatch):
    import socket
    import urllib.request
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    config = "".join(next(c["source"] for c in notebook["cells"] if c["id"] == "gpu4-02"))
    assert "RUN_LIVE_INFERENCE = False" in config
    assert "RUN_SAVED_REQUEST_LOOKUP = False" in config

    def no_network(*args, **kwargs):
        pytest.fail("Conflicting modes opened HTTP before the configuration check")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", no_network)
    both_on = config.replace("RUN_LIVE_INFERENCE = False", "RUN_LIVE_INFERENCE = True")
    both_on = both_on.replace(
        "RUN_SAVED_REQUEST_LOOKUP = False", "RUN_SAVED_REQUEST_LOOKUP = True"
    )
    with pytest.raises(ValueError, match="mutually exclusive"):
        exec(compile(both_on, "gpu4-02-both-enabled", "exec"), {"__name__": "__main__"})


def test_r8_batch_and_saved_lookup_both_reject_conflicting_modes(notebook_scope):
    scope = notebook_scope
    scope["RUN_LIVE_INFERENCE"] = True
    scope["RUN_SAVED_REQUEST_LOOKUP"] = True

    def must_not_touch_network(*args, **kwargs):
        pytest.fail("Mode conflict reached the network")

    scope["_preflight"] = must_not_touch_network
    scope["_prepare_saved_lookup"] = must_not_touch_network
    with pytest.raises(ValueError, match="mutually exclusive"):
        scope["_run_batch"](scope["CASES"][:1], scope["TARGETS"][:1])
    with pytest.raises(ValueError, match="mutually exclusive"):
        scope["_lookup_saved_request"](
            "8b84d0a7-6504-4b87-8ac1-6bb1eab3e753", scope["TARGETS"][0]["model_id"]
        )


@pytest.mark.parametrize("new_mode", ["mock", "modal-gpu-ornith", "modal-gpu-muse"])
def test_r8_saved_lookup_succeeds_after_gateway_mode_switch(
    notebook_scope, monkeypatch, new_mode
):
    from uuid import uuid4
    scope = notebook_scope
    original = {**scope["TARGETS"][0], "base_url": "https://example.invalid"}
    original["expected_mode"] = new_mode
    scope["TARGETS"] = [original]
    request_id = str(uuid4())
    monkeypatch.setenv(original["token_env"], "original-r8-client-private-token")
    calls = []

    def get_only(target, method, path, payload=None, **kwargs):
        calls.append((method, path, target.get("_token")))
        assert method == "GET" and payload is None
        assert path == "/v1/jobs/by-request/" + request_id
        assert target["_token"] == "original-r8-client-private-token"
        return 200, {"request_id": request_id, "status": "completed",
                     "kind": "generation", "model_used": original["model_id"], "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16"}

    scope["_request_json"] = get_only
    found = scope["_lookup_saved_request"](request_id, original["model_id"])
    assert found["status"] == "completed"
    assert calls == [
        ("GET", "/v1/jobs/by-request/" + request_id, "original-r8-client-private-token")
    ]


def test_r8_saved_lookup_rejects_unsafe_url_before_http(notebook_scope):
    scope = notebook_scope
    target = {**scope["TARGETS"][0], "base_url": "http://remote.example.invalid"}
    scope["TARGETS"] = [target]
    calls = []
    scope["_request_json"] = lambda *a, **k: calls.append((a, k))
    with pytest.raises(ValueError, match="HTTPS"):
        scope["_lookup_saved_request"](
            "8b84d0a7-6504-4b87-8ac1-6bb1eab3e753", target["model_id"]
        )
    assert not calls


def test_r8_saved_lookup_missing_token_before_http(notebook_scope, monkeypatch):
    scope = notebook_scope
    target = {**scope["TARGETS"][0], "base_url": "https://example.invalid"}
    scope["TARGETS"] = [target]
    monkeypatch.delenv(target["token_env"], raising=False)
    monkeypatch.setattr(scope["getpass"], "getpass", lambda prompt: "")
    scope["_request_json"] = lambda *a, **k: pytest.fail("Missing token contacted network")
    with pytest.raises(RuntimeError, match="Missing original client Bearer token"):
        scope["_lookup_saved_request"](
            "8b84d0a7-6504-4b87-8ac1-6bb1eab3e753", target["model_id"]
        )


@pytest.mark.parametrize(
    ("kind", "model_used", "expected_status"),
    [
        ("generation", None, "INVALID_RESULT"),
        ("generation", "different-model", "INVALID_RESULT"),
        ("benchmark", None, "INVALID_RESULT"),
        ("benchmark", "match", "INVALID_RESULT"),
        (None, "match", "INVALID_RESULT"),
        ("generation", "match", "completed"),
    ],
)
def test_r9_saved_lookup_requires_exact_single_model_generation_metadata(
    notebook_scope, kind, model_used, expected_status
):
    scope = notebook_scope
    request_id = "8b84d0a7-6504-4b87-8ac1-6bb1eab3e753"
    model_id = scope["TARGETS"][0]["model_id"]
    scope["_prepare_saved_lookup"] = lambda target: {
        **target, "base_url": "https://example.invalid", "_token": "original-token"
    }
    calls = []

    def get_only(target, method, path, payload=None, **kwargs):
        calls.append((method, path))
        assert method == "GET" and payload is None
        assert path == "/v1/jobs/by-request/" + request_id
        return 200, {
            "request_id": request_id, "status": "completed", "kind": kind,
            "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16",
            "model_used": model_id if model_used == "match" else model_used,
            "runs": [{"model_used": "some-other-model", "attempt": 1}],
        }

    scope["_request_json"] = get_only
    found = scope["_lookup_saved_request"](request_id, model_id)
    assert found["status"] == expected_status
    assert calls == [("GET", "/v1/jobs/by-request/" + request_id)]
    assert scope["REQUEST_LEDGER"] == {}
    if expected_status == "INVALID_RESULT":
        assert "no new POST" in found["note"]


def test_r9_noncanonical_uuid_error_is_bilingual_before_http(notebook_scope):
    scope = notebook_scope

    def no_network(*args, **kwargs):
        pytest.fail("Noncanonical UUID must fail before network")

    scope["_prepare_saved_lookup"] = no_network
    with pytest.raises(ValueError, match="UUIDv4.*Cần UUIDv4"):
        scope["_lookup_saved_request"](
            "8B84D0A7-6504-4B87-8AC1-6BB1EAB3E753",
            scope["TARGETS"][0]["model_id"]
        )


@pytest.mark.parametrize("field", (
    "POLL_INTERVAL_SECONDS", "HTTP_TIMEOUT_SECONDS", "MAX_WAIT_SECONDS",
))
@pytest.mark.parametrize("invalid", (0, -1, float("nan"), float("inf"), True, "6"))
def test_r10_timing_invalid_is_rejected_before_any_http(notebook_scope, field, invalid):
    scope = notebook_scope
    target = scope["TARGETS"][0]
    scope[field] = invalid

    def no_http(*args, **kwargs):
        pytest.fail("Invalid timing reached HTTP")
    scope["_preflight"] = no_http
    scope["_request_json"] = no_http
    with pytest.raises(ValueError, match="finite positive seconds.*phải là số giây"):
        scope["_run_batch"](scope["CASES"][:1], [target])
    with pytest.raises(ValueError, match=field):
        scope["_poll_job"](
            target, "8b84d0a7-6504-4b87-8ac1-6bb1eab3e753",
            {"status": "running"}, 0.5, ""
        )
    assert scope["REQUEST_LEDGER"] == {}


def test_r10_zero_interval_rejected_in_initial_configuration_cell(monkeypatch):
    import urllib.request
    import socket
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    config = "".join(next(c["source"] for c in notebook["cells"] if c["id"] == "gpu4-02"))
    assert "POLL_INTERVAL_SECONDS = 6" in config

    def no_network(*args, **kwargs):
        pytest.fail("Configuration error must occur before HTTP")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", no_network)
    changed = config.replace("POLL_INTERVAL_SECONDS = 6", "POLL_INTERVAL_SECONDS = 0", 1)
    with pytest.raises(ValueError, match="POLL_INTERVAL_SECONDS.*số giây"):
        exec(compile(changed, "gpu4-02-r10-config", "exec"), {"__name__": "__main__"})


def test_r10_timing_valid_small_positive_has_no_artificial_minimum(notebook_scope):
    scope = notebook_scope
    scope["POLL_INTERVAL_SECONDS"] = 0.0001
    scope["HTTP_TIMEOUT_SECONDS"] = 0.01
    scope["MAX_WAIT_SECONDS"] = 0.02
    assert scope["_validate_timing_configuration"]() is None


@pytest.mark.parametrize(("job_id", "status"), (
    (None, "completed"),
    ("", "completed"),
    ("not-a-uuid", "completed"),
    ("4EF5E21B-9C1F-4A26-BF5C-ED3A2307EA16", "completed"),
    ("00000000-0000-1000-8000-000000000000", "completed"),
    ("4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16", "unknown_status"),
    ("4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16", ""),
))
def test_r10_saved_lookup_rejects_malformed_job_id_or_status_before_confirming(
    notebook_scope, job_id, status,
):
    scope = notebook_scope
    request_id = "8b84d0a7-6504-4b87-8ac1-6bb1eab3e753"
    target = scope["TARGETS"][0]
    scope["_prepare_saved_lookup"] = lambda item: {
        **item, "base_url": "https://example.invalid", "_token": "offline-token"
    }
    calls = []

    def get_only(_target, method, path, payload=None, **kwargs):
        calls.append((method, path))
        assert method == "GET" and payload is None
        assert path == "/v1/jobs/by-request/" + request_id
        return 200, {
            "request_id": request_id, "job_id": job_id, "status": status,
            "kind": "generation", "model_used": target["model_id"],
        }
    scope["_request_json"] = get_only
    result = scope["_lookup_saved_request"](request_id, target["model_id"])
    assert result["status"] == "INVALID_RESULT"
    assert "no new POST" in result["note"]
    assert calls == [("GET", "/v1/jobs/by-request/" + request_id)]
    assert scope["REQUEST_LEDGER"] == {}


@pytest.mark.parametrize(("url", "part"), (
    ("https://name:pass@host.invalid", "không được chứa thông tin đăng nhập"),
    ("https://host.invalid?token=123", "không được chứa query"),
    ("http://host.invalid", "phải dùng HTTPS"),
))
def test_r10_gateway_url_errors_are_bilingual(notebook_scope, url, part):
    with pytest.raises(ValueError, match=part):
        notebook_scope["_safe_base_url"](url)


def test_r10_missing_gpu_mode_error_bilingual(notebook_scope):
    scope = notebook_scope
    target = {**scope["TARGETS"][0], "expected_mode": "", "base_url": "https://offline.invalid"}
    with pytest.raises(ValueError, match="Cần GPU mode hợp lệ"):
        scope["_preflight"]([target])

# The live path must enforce the same canonical identity as saved GET-only.
@pytest.mark.parametrize(("invalid_key", "invalid_value"), [
    ("job_id", None),
    ("job_id", "not-a-uuid"),
    ("kind", "benchmark"),
    ("model_used", "unrelated-model"),
    ("request_id", "different-request"),
    ("status", "unrecognized"),
])
def test_live_post_rejects_invalid_generation_identity_without_retry(
    example, invalid_key, invalid_value,
):
    scope, case, target, response = example
    calls = []

    def request_json(_target, method, path, payload=None, **kwargs):
        calls.append(method)
        assert method == "POST"
        job = response(payload["request_id"])
        job[invalid_key] = invalid_value
        return 202, job

    scope["_request_json"] = request_json
    row = scope["_run_generation"](case, target)
    assert row["status"] == "INVALID_RESULT"
    assert row["answer"] is None
    assert "không hợp lệ" in row["error"]
    assert scope["_run_generation"](case, target) == row
    assert calls == ["POST"]


@pytest.mark.parametrize(("invalid_key", "invalid_value"), [
    ("job_id", "2774768f-56ba-4bfc-a809-7a7c37913145"),
    ("kind", "benchmark"),
    ("model_used", "unrelated-model"),
    ("request_id", "different-request"),
    ("job_id", None),
    ("status", "unrecognized"),
])
def test_live_poll_rejects_mismatched_get_and_preserves_original_job(
    example, invalid_key, invalid_value,
):
    scope, case, target, response = example
    methods = []
    original_job_id = "fa149b7b-0800-4071-a02b-3a11e4623243"

    def request_json(_target, method, path, payload=None, **kwargs):
        methods.append(method)
        if method == "POST":
            return 202, {
                **response(payload["request_id"]), "job_id": original_job_id,
                "status": "queued",
            }
        job = response(path.rsplit("/", 1)[-1])
        job["job_id"] = original_job_id
        job[invalid_key] = invalid_value
        return 200, job

    scope["_request_json"] = request_json
    row = scope["_run_generation"](case, target)
    assert row["status"] == "INVALID_RESULT"
    assert row["answer"] is None
    assert row["job_id"] == original_job_id
    assert "không hợp lệ" in row["error"]
    assert scope["_run_generation"](case, target) == row
    assert methods == ["POST", "GET"]


def test_live_post_get_valid_generation_identity_completes(example):
    scope, case, target, response = example
    methods = []
    original_job_id = "fa149b7b-0800-4071-a02b-3a11e4623243"

    def request_json(_target, method, path, payload=None, **kwargs):
        methods.append(method)
        if method == "POST":
            return 202, {
                **response(payload["request_id"]), "job_id": original_job_id,
                "status": "queued",
            }
        return 200, {**response(path.rsplit("/", 1)[-1]), "job_id": original_job_id}

    scope["_request_json"] = request_json
    row = scope["_run_generation"](case, target)
    assert row["status"] == "completed"
    assert row["job_id"] == original_job_id
    assert row["answer"] == "Fixture answer"
    assert methods == ["POST", "GET"]


@pytest.mark.parametrize("invalid", [
    {"job_id": None}, {"kind": "benchmark"}, {"model_used": "unrelated"},
])
def test_untimed_429_manual_lookup_rejects_invalid_job_without_repost(
    example, invalid,
):
    scope, case, target, response = example
    methods = []
    def request_json(_target, method, path, payload=None, **kwargs):
        methods.append(method)
        if method == "POST":
            return 429, {}
        return 200, {**response(path.rsplit("/", 1)[-1]), **invalid}
    scope["_request_json"] = request_json
    first = scope["_run_generation"](case, target)
    scope["APPROVED_UNTIMED_429_REQUEST_IDS"].add(first["request_id"])
    assert scope["_run_generation"](case, target) == first
    assert methods == ["POST", "GET"]


def test_notebook_remaining_human_facing_errors_have_bilingual_context(example):
    scope, case, target, response = example
    with pytest.raises(ValueError, match="Cần xác thực"):
        scope["_job_key"](case, {k: v for k, v in target.items() if k != "_token"})
    failures = [
        ({"model_used": "another"}, "model khác"),
        ({"mock": True}, "non-mock"),
        ({"result": None}, "văn bản"),
        ({"result": {"type": "text", "text": "   "}}, "văn bản trống"),
    ]
    for changed, vietnamese in failures:
        job = {**response("original-request"), **changed}
        row = scope["_extract_record"](case, target, "original-request", job, 3, "")
        assert row["status"] == "INVALID_RESULT"
        assert vietnamese in row["error"]


@pytest.mark.parametrize(("formula", "expected"), [
    ("=1+1", "'=1+1"),
    (" @SUM(1,2)", "' @SUM(1,2)"),
    ("\t+cmd", "'\t+cmd"),
    ("\n-1", "'\n-1"),
    ("\u00a0@SUM(A1)", "'\u00a0@SUM(A1)"),
    ("\ufeff =1+1", "'\ufeff =1+1"),
    (" \ufeff =1+1", "' \ufeff =1+1"),
    ("\u200b\t+cmd", "'\u200b\t+cmd"),
    (" \u200b \t+cmd", "' \u200b \t+cmd"),
    ("\ufeff \u200b\n@SUM(A1)", "'\ufeff \u200b\n@SUM(A1)"),
    ("\u200b\ufeff\t-1", "'\u200b\ufeff\t-1"),
    (" \ufeff \u200b safe-text", " \ufeff \u200b safe-text"),
])
def test_csv_export_quotes_operator_formula_strings_without_mutating_data(
    example, tmp_path, formula, expected,
):
    import csv
    scope, case, target, response = example
    record = scope["_extract_record"](case, target, "original-request",
                                      response("original-request"), 2.5, "")
    record["comparison_run_id"] = formula
    record["deployment_hardware"] = formula
    record["client_e2e_s"] = 2.5
    scope["results"] = [record]
    scope["EXPORT_METRICS_CSV"] = True
    scope["METRICS_CSV_PATH"] = str(tmp_path / "formula-export.csv")
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cell = next(c for c in notebook["cells"] if c["id"] == "gpu4-14")
    exec(compile("".join(cell["source"]), "gpu4-14", "exec"), scope)
    with (tmp_path / "formula-export.csv").open(newline="", encoding="utf-8") as file:
        saved = list(csv.DictReader(file))
    assert saved[0]["comparison_run_id"] == expected
    assert saved[0]["deployment_hardware"] == expected
    assert saved[0]["client_e2e_s"] == "2.5"
    assert record["comparison_run_id"] == formula
    assert record["deployment_hardware"] == formula


def test_csv_export_preserves_normal_run_id_and_numeric_metrics(example, tmp_path):
    import csv
    scope, case, target, response = example
    record = scope["_extract_record"](case, target, "original-request",
                                      response("original-request"), 2.5, "")
    scope["results"] = [record]
    scope["EXPORT_METRICS_CSV"] = True
    scope["METRICS_CSV_PATH"] = str(tmp_path / "ordinary.csv")
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cell = next(c for c in notebook["cells"] if c["id"] == "gpu4-14")
    exec(compile("".join(cell["source"]), "gpu4-14", "exec"), scope)
    with (tmp_path / "ordinary.csv").open(newline="", encoding="utf-8") as file:
        saved = list(csv.DictReader(file))
    assert saved[0]["comparison_run_id"] == record["comparison_run_id"]
    assert saved[0]["client_e2e_s"] == "2.5"


@pytest.mark.parametrize(("field", "identifiers", "vietnamese"), [
    ("id", (), "Chọn các ID không trùng nhau"),
    ("id", ("programming", "programming"), "Chọn các ID không trùng nhau"),
    ("id", ("unknown-case",), "ID không xác định"),
])
def test_case_selection_validation_is_bilingual(notebook_scope, field, identifiers, vietnamese):
    with pytest.raises(ValueError, match=vietnamese):
        notebook_scope["_select"](notebook_scope["CASES"], field, identifiers)


def test_model_selection_validation_is_bilingual(notebook_scope):
    with pytest.raises(ValueError, match="ID không xác định"):
        notebook_scope["_select"](notebook_scope["TARGETS"], "model_id", ("unknown-model",))


def test_preflight_token_prompt_is_fully_bilingual(example, monkeypatch):
    scope, _, target, _ = example
    prepared = {k: v for k, v in target.items() if k != "_token"}
    monkeypatch.delenv(target["token_env"], raising=False)
    prompts = []

    def getpass(prompt):
        prompts.append(prompt)
        return "offline-private-test-token"

    def request_json(_target, method, path, payload=None, **kwargs):
        assert method == "GET"
        if path == "/health":
            return 200, {"status": "ok", "mode": target["expected_mode"]}
        if path.startswith("/v1/models/"):
            return 200, {"model_id": target["model_id"], "status": "ready"}
        pytest.fail("Unexpected preflight endpoint")

    monkeypatch.setattr(scope["getpass"], "getpass", getpass)
    scope["_request_json"] = request_json
    got = scope["_preflight"]([prepared])
    assert got[0]["_token"] == "offline-private-test-token"
    assert len(prompts) == 1
    assert "Bearer token for" in prompts[0]
    assert "Token Bearer cho" in prompts[0]
