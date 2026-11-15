"""Check the GPU API notebook against HTTP fixtures without spending GPU time."""
from __future__ import annotations

import csv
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


def test_notebook_schema_bilingual_pairs_and_empty_outputs():
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    assert not list(iter_validate(notebook))
    cells = notebook["cells"]
    assert len({cell["id"] for cell in cells}) == len(cells)
    markdown = {cell["id"] for cell in cells if cell["cell_type"] == "markdown"}
    assert markdown
    assert all((key[:-3] if key.endswith("-vi") else key + "-vi") in markdown for key in markdown)
    assert all(not cell.get("outputs") and cell.get("execution_count") is None
               for cell in cells if cell["cell_type"] == "code")


def test_markdown_navigation_resolves_in_the_same_language():
    import re

    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cells = [c for c in notebook["cells"] if c["cell_type"] == "markdown"]
    anchors = {}
    for cell in cells:
        source = "".join(cell["source"])
        for anchor in re.findall(r'<a id="([^"]+)"></a>', source):
            assert anchor not in anchors
            anchors[anchor] = cell["id"]
    assert anchors
    for cell in cells:
        source = "".join(cell["source"])
        links = re.findall(r"\]\(#([\w-]+)\)", source)
        assert all(link in anchors for link in links)
        assert all(anchors[link].endswith("-vi") == cell["id"].endswith("-vi") for link in links)


def test_notebook_essential_configuration_is_present(notebook_scope):
    assert {"RUN_MODE", "SELECTED_MODELS", "COMPARISON_TYPE", "MAX_OUTPUT_TOKENS",
            "TEMPERATURE", "TOP_P", "SECRET_PROVIDER", "EXPORT_METRICS_CSV",
            "SAVED_REQUEST_ID", "SAVED_MODEL_ID"} <= notebook_scope.keys()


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
            return 200, {"model_id": target["model_id"], "quantization": target["reference_quantization"], "revision": target["reference_weight_revision"], "runtime": target["reference_backend"]}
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
    assert scope["_run_batch"]([case], [target]) == [{**rejected, "result_source": "cached_ledger"}]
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
    assert "peak_gpu_memory_mib" not in row and "cold_start_ms" not in row
    assert row["server_total_ms"] is None
    table = scope["_results_html"]([row])
    assert all(value in table for value in ("Observed GPU MiB", "16384", "Worker (s)", "24.60"))


def test_native_rate_is_not_recomputed_from_api_usage(example):
    scope, case, target, response = example
    job = response("fixture-request")
    job["metrics"] = {
        "output_tokens": 80, "prefill_ms": 50, "prefill_tokens": 10,
        "reading_tokens_per_s": 200, "decode_ms": 40, "decode_steps": 1,
        "decode_tokens_per_s": 25, "engine_ttft_ms": 50, "engine_tpot_ms": 40,
        "total_ms": 150, "queue_ms": 20,
    }
    row = scope["_extract_record"](case, target, job["request_id"], job, 1, "")
    assert row["decode_tokens_per_s"] == 25
    assert row["reading_tokens_per_s"] == 200
    assert row["engine_tpot_ms"] == 40 and row["server_total_ms"] == 150
    assert "Engine TTFT (ms)" in scope["_results_html"]([row])
    job["metrics"] = {"output_tokens": 80, "decode_ms": 40,
                      "reading_tokens_per_s": float("nan"), "engine_ttft_ms": True}
    row = scope["_extract_record"](case, target, job["request_id"], job, 1, "")
    assert row["decode_tokens_per_s"] is None
    assert row["reading_tokens_per_s"] is None and row["engine_ttft_ms"] is None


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
    scope["RESULT_CONFIG_SNAPSHOT"] = scope["_result_config_snapshot"]()
    scope["EXPORT_METRICS_CSV"] = True
    monkeypatch.chdir(tmp_path)
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cell = next(cell for cell in notebook["cells"] if cell["id"] == "gpu4-14")
    export = compile("".join(cell["source"]), cell["id"], "exec")
    for filename in ("batch-one.csv", "batch-two.csv"):
        scope["METRICS_CSV_PATH"] = filename
        exec(export, scope)
        content = (tmp_path / filename.replace(".csv", ".partial.csv")).read_text()
        assert not (tmp_path / filename).exists()
        assert "observed_gpu_memory_mib" in content and "worker_elapsed_seconds" in content
        assert "16384" in content and "24.6" in content
        row = next(csv.DictReader(content.splitlines()))
        assert row["temperature"] == str(scope["TEMPERATURE"])
        assert row["top_p"] == str(scope["TOP_P"])
        assert row["max_output_tokens"] == str(scope["MAX_OUTPUT_TOKENS"])
        assert "fixture-request" not in content and "Fixture answer" not in content
        exec(export, scope)
        assert (tmp_path / filename.replace(".csv", ".partial.1.csv")).read_text() == content
        assert (tmp_path / filename.replace(".csv", ".partial.csv")).read_text() == content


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
    setup = next(cell for cell in notebook["cells"] if cell["id"] == "gpu4-setup")
    code = compile("".join(config["source"]) + "\n" + "".join(setup["source"]), "gpu4-02", "exec")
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


def test_saved_request_lookup_disabled_by_default(notebook_scope):
    assert notebook_scope["RUN_SAVED_REQUEST_LOOKUP"] is False
    assert not notebook_scope["SAVED_REQUEST_ID"]
    assert not notebook_scope["SAVED_MODEL_ID"]
    assert not notebook_scope["REQUEST_LEDGER"]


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
            return 200, {"model_id": target["model_id"], "quantization": target["reference_quantization"], "revision": target["reference_weight_revision"], "runtime": target["reference_backend"]}
        return 200, {"request_id": request_id, "status": "completed",
                     "kind": "generation", "model_used": target["model_id"], "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16"}
    scope["getpass"].getpass = lambda prompt: "offline-original-token-123456"
    scope["_request_json"] = request_json
    result = scope["_lookup_saved_request"](request_id, target["model_id"])
    assert result["status"] == "completed"
    assert calls == ["/v1/jobs/by-request/" + request_id]


@pytest.mark.parametrize("mode,flags", [
    ("preview", (False, False, False)), ("live", (True, False, False)),
    ("preflight", (False, True, False)), ("lookup", (False, False, True)),
])
def test_run_mode_dropdown_derives_exclusive_flags(mode, flags):
    scope = {}
    config = _notebook_code("gpu4-02").replace('RUN_MODE = "preview"', f'RUN_MODE = "{mode}"')
    exec(config, scope)
    assert tuple(scope[k] for k in (
        "RUN_LIVE_INFERENCE", "RUN_CONNECTION_PREFLIGHT", "RUN_SAVED_REQUEST_LOOKUP"
    )) == flags
    assert scope["CONFIRMED_LIVE_JOB_COUNT"] == (None if mode == "live" else 0)


def test_invalid_run_mode_rejected_before_http():
    config = _notebook_code("gpu4-02").replace('RUN_MODE = "preview"', 'RUN_MODE = "invalid"')
    with pytest.raises(ValueError, match="Choose preview"):
        exec(config, {})


def test_live_mode_automatically_freezes_selected_count(notebook_scope, monkeypatch):
    monkeypatch.setenv("LLM_TEXT_API_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", "fixture-only")
    scope = notebook_scope
    exec(_notebook_code("gpu4-02").replace('RUN_MODE = "preview"', 'RUN_MODE = "live"'), scope)
    scope["COMPARISON_TYPE"] = "both"
    exec(_notebook_code("gpu4-06"), scope)
    assert scope["CONFIRMED_LIVE_JOB_COUNT"] == 36
    assert not scope["REQUEST_LEDGER"]



def test_batch_and_saved_lookup_both_reject_conflicting_modes(notebook_scope):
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
def test_saved_lookup_succeeds_after_gateway_mode_switch(
    notebook_scope, monkeypatch, new_mode
):
    from uuid import uuid4
    scope = notebook_scope
    original = {**scope["TARGETS"][0], "base_url": "https://example.invalid"}
    original["expected_mode"] = new_mode
    scope["TARGETS"] = [original]
    request_id = str(uuid4())
    monkeypatch.setenv(original["token_env"], "original-client-private-token")
    calls = []

    def get_only(target, method, path, payload=None, **kwargs):
        calls.append((method, path, target.get("_token")))
        assert method == "GET" and payload is None
        assert path == "/v1/jobs/by-request/" + request_id
        assert target["_token"] == "original-client-private-token"
        return 200, {"request_id": request_id, "status": "completed",
                     "kind": "generation", "model_used": original["model_id"], "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16"}

    scope["_request_json"] = get_only
    found = scope["_lookup_saved_request"](request_id, original["model_id"])
    assert found["status"] == "completed"
    assert calls == [
        ("GET", "/v1/jobs/by-request/" + request_id, "original-client-private-token")
    ]


def test_saved_lookup_rejects_unsafe_url_before_http(notebook_scope):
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


def test_saved_lookup_missing_token_before_http(notebook_scope, monkeypatch):
    scope = notebook_scope
    target = {**scope["TARGETS"][0], "base_url": "https://example.invalid"}
    scope["TARGETS"] = [target]
    monkeypatch.delenv(target["token_env"], raising=False)
    monkeypatch.setattr(scope["getpass"], "getpass", lambda prompt: "")
    scope["_request_json"] = lambda *a, **k: pytest.fail("Missing token contacted network")
    with pytest.raises(RuntimeError, match="Missing current Bearer token for the original client"):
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
def test_saved_lookup_requires_exact_single_model_generation_metadata(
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


def test_noncanonical_uuid_error_is_bilingual_before_http(notebook_scope):
    scope = notebook_scope

    def no_network(*args, **kwargs):
        pytest.fail("Noncanonical UUID must fail before network")

    scope["_prepare_saved_lookup"] = no_network
    with pytest.raises(ValueError, match="canonical UUIDv4"):
        scope["_lookup_saved_request"](
            "8B84D0A7-6504-4B87-8AC1-6BB1EAB3E753",
            scope["TARGETS"][0]["model_id"]
        )


@pytest.mark.parametrize(("field", "invalid"), [
    ("POLL_INTERVAL_SECONDS", 0), ("HTTP_TIMEOUT_SECONDS", -1),
    ("MAX_WAIT_SECONDS", float("nan")), ("MAX_BATCH_WAIT_SECONDS", float("inf")),
    ("POLL_INTERVAL_SECONDS", True), ("HTTP_TIMEOUT_SECONDS", "6"),
])
def test_timing_invalid_is_rejected_before_any_http(notebook_scope, field, invalid):
    scope = notebook_scope
    target = scope["TARGETS"][0]
    scope[field] = invalid

    def no_http(*args, **kwargs):
        pytest.fail("Invalid timing reached HTTP")
    scope["_preflight"] = no_http
    scope["_request_json"] = no_http
    with pytest.raises(ValueError, match="finite positive seconds"):
        scope["_run_batch"](scope["CASES"][:1], [target])
    with pytest.raises(ValueError, match=field):
        scope["_poll_job"](
            target, "8b84d0a7-6504-4b87-8ac1-6bb1eab3e753",
            {"status": "running"}, 0.5, ""
        )
    assert scope["REQUEST_LEDGER"] == {}


def test_zero_interval_rejected_in_initial_configuration_cell(monkeypatch):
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
    with pytest.raises(ValueError, match="POLL_INTERVAL_SECONDS.*finite positive seconds"):
        exec(compile(changed + "\n" + _notebook_code("gpu4-setup"), "gpu4-02-r10-config", "exec"), {"__name__": "__main__"})


def test_timing_valid_small_positive_has_no_artificial_minimum(notebook_scope):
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
def test_saved_lookup_rejects_malformed_job_id_or_status_before_confirming(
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
    ("https://name:pass@host.invalid", "without embedded credentials"),
    ("https://host.invalid?token=123", "cannot contain a query"),
    ("http://host.invalid", "require HTTPS"),
))
def test_gateway_url_errors_are_bilingual(notebook_scope, url, part):
    with pytest.raises(ValueError, match=part):
        notebook_scope["_safe_base_url"](url)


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
    assert "invalid generation job response" in row["error"]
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
    assert "invalid generation job response" in row["error"]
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
    scope["RESULT_CONFIG_SNAPSHOT"] = scope["_result_config_snapshot"]()
    scope["EXPORT_METRICS_CSV"] = True
    scope["METRICS_CSV_PATH"] = str(tmp_path / "formula-export.csv")
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cell = next(c for c in notebook["cells"] if c["id"] == "gpu4-14")
    exec(compile("".join(cell["source"]), "gpu4-14", "exec"), scope)
    with (tmp_path / "formula-export.partial.csv").open(newline="", encoding="utf-8") as file:
        saved = list(csv.DictReader(file))
    assert saved[0]["comparison_run_id"] == expected
    assert saved[0]["deployment_hardware"] == expected
    assert saved[0]["client_e2e_s"] == "2.5"
    assert record["comparison_run_id"] == formula
    assert record["deployment_hardware"] == formula


def test_csv_export_preserves_normal_run_id_and_numeric_metrics(example, tmp_path):
    import csv
    scope, case, target, response = example
    job = response("original-request")
    job["metrics"] = {"total_ms": 150, "queue_ms": 10, "prefill_tokens": 5,
                      "prefill_ms": 20, "reading_tokens_per_s": 250,
                      "decode_steps": 1, "decode_ms": 40, "decode_tokens_per_s": 25,
                      "engine_ttft_ms": 20, "engine_tpot_ms": 40}
    record = scope["_extract_record"](case, target, "original-request", job, 2.5, "")
    scope["results"] = [record]
    scope["RESULT_CONFIG_SNAPSHOT"] = scope["_result_config_snapshot"]()
    scope["EXPORT_METRICS_CSV"] = True
    scope["METRICS_CSV_PATH"] = str(tmp_path / "ordinary.csv")
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cell = next(c for c in notebook["cells"] if c["id"] == "gpu4-14")
    exec(compile("".join(cell["source"]), "gpu4-14", "exec"), scope)
    with (tmp_path / "ordinary.partial.csv").open(newline="", encoding="utf-8") as file:
        saved = list(csv.DictReader(file))
    assert len(saved[0]) == 43
    assert not {"cold_start_ms", "peak_gpu_memory_mib"} & saved[0].keys()
    assert saved[0]["comparison_run_id"] == record["comparison_run_id"]
    assert saved[0]["client_e2e_s"] == "2.5"
    for key in ("server_total_ms", "queue_ms", "prefill_tokens", "prefill_ms",
                "reading_tokens_per_s", "decode_steps", "decode_ms",
                "decode_tokens_per_s", "engine_ttft_ms", "engine_tpot_ms"):
        assert float(saved[0][key]) == record[key]


@pytest.mark.parametrize(("field", "identifiers", "vietnamese"), [
    ("id", (), "Select distinct IDs"),
    ("id", ("programming", "programming"), "Select distinct IDs"),
    ("id", ("unknown-case",), "Unknown IDs"),
])
def test_case_selection_validation_is_bilingual(notebook_scope, field, identifiers, vietnamese):
    with pytest.raises(ValueError, match=vietnamese):
        notebook_scope["_select"](notebook_scope["CASES"], field, identifiers)


def test_model_selection_validation_is_bilingual(notebook_scope):
    with pytest.raises(ValueError, match="Unknown IDs"):
        notebook_scope["_select"](notebook_scope["TARGETS"], "model_id", ("unknown-model",))


def test_saved_lookup_details_default_off_and_get_only(notebook_scope):
    scope = notebook_scope
    request_id = "b2a330ca-ea35-40cf-83ae-91787d01c678"
    model_id = scope["TARGETS"][0]["model_id"]
    scope["_prepare_saved_lookup"] = lambda target: {
        **target, "base_url": "https://example.invalid", "_token": "private-original-token"
    }
    methods = []
    def get_only(target, method, path, payload=None, **kwargs):
        methods.append(method)
        assert method == "GET" and payload is None
        assert target["_token"] == "private-original-token"
        return 200, {
            "request_id": request_id,
            "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16",
            "kind": "generation", "model_used": model_id, "status": "completed",
            "mock": False,
            "result": {"type": "text", "synthetic": False, "text": "Private example answer"},
            "metrics": {"input_tokens": 15, "output_tokens": 9, "decode_ms": 120,
                        "queue_ms": 10, "client_token": "should-never-appear"},
        }
    scope["_request_json"] = get_only
    assert scope["SAVED_LOOKUP_SHOW_RESULT"] is False
    hidden = scope["_lookup_saved_request"](request_id, model_id)
    assert hidden["status"] == "completed" and "answer" not in hidden
    assert "metrics" not in hidden
    scope["SAVED_LOOKUP_SHOW_RESULT"] = True
    shown = scope["_lookup_saved_request"](request_id, model_id)
    assert shown["status"] == "completed"
    assert shown["answer"] == "Private example answer"
    assert shown["metrics"] == {"queue_ms": 10, "decode_ms": 120,
                                 "input_tokens": 15, "output_tokens": 9}
    assert "token" not in str(shown).lower().replace("tokens", "")
    assert "client_e2e_s" not in shown
    assert scope["results"] == []
    assert scope["REQUEST_LEDGER"] == {}
    assert methods == ["GET", "GET"]


@pytest.mark.parametrize(("mock","synthetic","text"), [
    (True, False, "real-looking"), (False, True, "fake"),
    (False, False, ""), (False, False, None),
])
def test_saved_lookup_opt_in_rejects_fake_or_empty_completion(
    notebook_scope, mock, synthetic, text,
):
    scope = notebook_scope
    request_id = "b2a330ca-ea35-40cf-83ae-91787d01c678"
    model_id = scope["TARGETS"][0]["model_id"]
    scope["SAVED_LOOKUP_SHOW_RESULT"] = True
    scope["_prepare_saved_lookup"] = lambda target: {
        **target, "base_url": "https://example.invalid", "_token": "secret"
    }
    scope["_request_json"] = lambda target, method, path, payload=None, **kwargs: (
        200, {"request_id": request_id, "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16",
              "kind": "generation", "model_used": model_id, "status": "completed",
              "mock": mock, "result": {"type": "text", "synthetic": synthetic, "text": text}}
    )
    row = scope["_lookup_saved_request"](request_id, model_id)
    assert row["status"] == "INVALID_RESULT"
    assert "answer" not in row and "metrics" not in row
    assert scope["REQUEST_LEDGER"] == {}


def test_saved_lookup_accepts_real_gpu_parser_result_without_synthetic_marker(notebook_scope):
    from multi_model_llm_text_ai_inference.engines.llama_cpp import (
        _parse_chat_completion_response,
    )

    scope = notebook_scope
    # The adapter itself does NOT set result.synthetic=False. Do not invent
    # such a field in the fixture: this is the actual parser result contract.
    parsed, prompt_tokens, completion_tokens = _parse_chat_completion_response(
        json.dumps({
            "choices": [{"message": {"content": "Real parser answer"},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8},
        }).encode("utf-8")
    )
    assert parsed["type"] == "text" and "synthetic" not in parsed
    target = scope["TARGETS"][1]  # Ornith parser -> Ornith model.
    model_id = target["model_id"]
    assert parsed["model"] == model_id
    request_id = "d9db313f-bff6-4a0a-a62c-f94e33b4fb0c"
    scope["SAVED_LOOKUP_SHOW_RESULT"] = True
    scope["_prepare_saved_lookup"] = lambda target: {
        **target, "base_url": "https://example.invalid",
        "_token": "private-original-client-token",
    }
    calls = []

    def get_only(prepared, method, path, payload=None, **kwargs):
        calls.append((method, path))
        assert method == "GET" and payload is None
        assert prepared["_token"] == "private-original-client-token"
        return 200, {
            "request_id": request_id,
            "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16",
            "kind": "generation",
            "model_used": model_id,
            "status": "completed",
            "mock": False,
            "result": parsed,
            "metrics": {
                "input_tokens": prompt_tokens,
                "output_tokens": completion_tokens,
                "secret_unapproved_metric": "must-not-appear",
            },
        }

    scope["_request_json"] = get_only
    view = scope["_lookup_saved_request"](request_id, model_id)
    assert view["status"] == "completed"
    assert view["answer"] == "Real parser answer"
    assert view["metrics"] == {"input_tokens": 12, "output_tokens": 8}
    assert view["job_id"] == "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16"
    assert view["model_used"] == model_id
    assert "secret_unapproved_metric" not in str(view)
    assert "client_e2e_s" not in view
    assert calls == [("GET", "/v1/jobs/by-request/" + request_id)]
    assert scope["REQUEST_LEDGER"] == {}
    assert scope["results"] == []


@pytest.mark.parametrize("synthetic_value", [True, "false", None, 1])
def test_saved_lookup_rejects_explicit_synthetic_and_malformed_markers(
    notebook_scope, synthetic_value,
):
    scope = notebook_scope
    scope["SAVED_LOOKUP_SHOW_RESULT"] = True
    request_id = "d9db313f-bff6-4a0a-a62c-f94e33b4fb0c"
    model_id = scope["TARGETS"][1]["model_id"]
    scope["_prepare_saved_lookup"] = lambda target: {
        **target, "base_url": "https://example.invalid", "_token": "private-token"
    }
    def get_only(target, method, path, payload=None, **kwargs):
        assert method == "GET" and payload is None
        return 200, {
            "request_id": request_id,
            "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16",
            "kind": "generation", "status": "completed",
            "model_used": model_id, "mock": False,
            "result": {"type": "text", "text": "Spoofed answer",
                       "synthetic": synthetic_value},
        }
    scope["_request_json"] = get_only
    view = scope["_lookup_saved_request"](request_id, model_id)
    assert view["status"] == "INVALID_RESULT"
    assert "answer" not in view
    assert scope["REQUEST_LEDGER"] == {}


def test_missing_selected_url_names_its_environment_variable(notebook_scope):
    target = {**notebook_scope["TARGETS"][0], "base_url": " "}
    with pytest.raises(ValueError, match="LLM_TEXT_API_BASE_URL"):
        notebook_scope["_preflight"]([target])


def test_changed_credential_cannot_resubmit_unresolved_case(example):
    scope, case, target, _ = example
    calls = []

    def request_json(current, method, path, payload=None, **kwargs):
        calls.append(method)
        if method == "POST":
            raise TimeoutError
        return 503, {}

    scope["_request_json"] = request_json
    original = scope["_run_generation"](case, target)
    assert original["status"] == "UNRESOLVED"
    with pytest.raises(RuntimeError, match="RUN_MODE=lookup"):
        scope["_run_generation"](case, {**target, "_token": "rotated-token"})
    assert calls == ["POST", "GET"]


def test_interrupted_batch_preserves_current_rows_not_previous_results(example, tmp_path):
    scope, case, target, response = example
    second = {**scope["TARGETS"][1], "base_url": target["base_url"], "_token": "new-token"}
    prior = {**second, "_token": "old-token"}
    scope["REQUEST_LEDGER"][scope["_job_key"](case, prior)] = {
        "request_id": str(scope["uuid"].uuid4()), "record": {"status": "UNRESOLVED"},
    }
    scope["results"] = [{"comparison_run_id": "previous-run", "status": "completed"}]
    scope["RUN_LIVE_INFERENCE"] = True
    scope["selected_cases"], scope["selected_targets"] = [case], [target, second]
    scope["CONFIRMED_LIVE_JOB_COUNT"] = 2
    scope["SELECTED_CASES"] = (case["id"],)
    scope["SELECTED_MODELS"] = (target["model_id"], second["model_id"])
    scope["_preflight"] = lambda targets: targets
    calls = []

    def request_json(current, method, path, payload=None, **kwargs):
        calls.append((current["model_id"], method))
        return 202, response(payload["request_id"])

    scope["_request_json"] = request_json
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cells = {c["id"]: "".join(c["source"]) for c in notebook["cells"]}
    with pytest.raises(RuntimeError, match="RUN_MODE=lookup"):
        exec(cells["gpu4-10"], scope)
    assert scope["BATCH_STATE"] == "interrupted"
    assert len(scope["results"]) == 1
    assert scope["results"][0]["model"] == target["model_id"]
    assert scope["results"][0]["comparison_run_id"] == scope["COMPARISON_RUN_ID"]
    assert calls == [(target["model_id"], "POST")]
    assert scope["REQUEST_LEDGER"][scope["_job_key"](case, prior)]["record"]["status"] == "UNRESOLVED"
    scope["EXPORT_METRICS_CSV"] = True
    scope["METRICS_CSV_PATH"] = str(tmp_path / "interrupted.csv")
    with pytest.raises(RuntimeError, match="Interrupted batch"):
        exec(cells["gpu4-14"], scope)
    assert not (tmp_path / "interrupted.csv").exists()


def test_preflight_exception_clears_previous_batch_results(notebook_scope):
    scope = notebook_scope
    scope["RUN_LIVE_INFERENCE"] = True
    scope["results"] = [{"status": "completed"}]
    scope["CONFIRMED_LIVE_JOB_COUNT"] = 16

    def fail_preflight(targets):
        raise ValueError("fixture preflight failure")

    scope["_preflight"] = fail_preflight
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    source = "".join(next(c["source"] for c in notebook["cells"] if c["id"] == "gpu4-10"))
    with pytest.raises(ValueError, match="fixture preflight"):
        exec(source, scope)
    assert scope["results"] == []
    assert scope["BATCH_STATE"] == "interrupted"

def _notebook_code(cell_id):
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    return "".join(next(c["source"] for c in notebook["cells"] if c["id"] == cell_id))


def _complete_fixture_batch(example):
    scope, case, target, response = example
    scope["RUN_LIVE_INFERENCE"] = True
    scope["selected_cases"], scope["selected_targets"] = [case], [target]
    scope["CONFIRMED_LIVE_JOB_COUNT"] = 1
    scope["SELECTED_CASES"], scope["SELECTED_MODELS"] = (case["id"],), (target["model_id"],)
    scope["_preflight"] = lambda targets: targets
    scope["_request_json"] = lambda target, method, path, payload=None, **kw: (
        202, response(payload["request_id"])
    )
    exec(_notebook_code("gpu4-10"), scope)
    assert scope["BATCH_STATE"] == "completed"
    return scope


def test_invalid_target_selection_invalidates_old_results_and_blocks_submission(example, tmp_path):
    scope = _complete_fixture_batch(example)
    ledger = dict(scope["REQUEST_LEDGER"])
    scope["COMPARISON_RUN_ID"] = "new-experiment"
    scope["SELECTED_MODELS"] = ("unknown-model",)
    code = _notebook_code("gpu4-06")
    with pytest.raises(ValueError, match="Unknown IDs"):
        exec(code, scope)
    assert scope["results"] == []
    assert not scope["_SELECTION_READY"]
    assert scope["REQUEST_LEDGER"] == ledger
    scope["EXPORT_METRICS_CSV"] = True
    scope["METRICS_CSV_PATH"] = str(tmp_path / "stale.csv")
    with pytest.raises(RuntimeError, match="Nothing to export"):
        exec(_notebook_code("gpu4-14"), scope)
    with pytest.raises(RuntimeError, match="Run valid task"):
        exec(_notebook_code("gpu4-10"), scope)
    assert scope["REQUEST_LEDGER"] == ledger
    assert not (tmp_path / "stale.csv").exists()


@pytest.mark.parametrize("field,value", [
    ("COMPARISON_RUN_ID", "new-experiment"),
    ("TEMPERATURE", 0.5),
    ("TOP_P", 0.8),
    ("SELECTED_MODELS", ("muse_glimmer_30b",)),
    ("RUN_LIVE_INFERENCE", False),
])
def test_changed_configuration_blocks_stale_display_and_export(example, tmp_path, capsys, field, value):
    scope = _complete_fixture_batch(example)
    scope[field] = value
    exec(_notebook_code("gpu4-12"), scope)
    assert "Configuration changed; rerun the batch" in capsys.readouterr().out
    scope["EXPORT_METRICS_CSV"] = True
    scope["METRICS_CSV_PATH"] = str(tmp_path / "stale.csv")
    with pytest.raises(RuntimeError, match="Configuration changed"):
        exec(_notebook_code("gpu4-14"), scope)
    assert not (tmp_path / "stale.csv").exists()


@pytest.mark.parametrize("cell_id", ["gpu4-02", "gpu4-04", "gpu4-06"])
def test_rerun_setup_cell_clears_results_but_retains_ledger(example, cell_id):
    scope = _complete_fixture_batch(example)
    ledger = dict(scope["REQUEST_LEDGER"])
    exec(_notebook_code(cell_id), scope)
    assert scope["results"] == []
    assert scope["RESULT_CONFIG_SNAPSHOT"] is None
    assert scope["REQUEST_LEDGER"] == ledger


def test_changed_selection_cannot_submit_previous_targets(example):
    scope = _complete_fixture_batch(example)
    scope["SELECTED_MODELS"] = ("muse_glimmer_30b",)
    ledger = dict(scope["REQUEST_LEDGER"])
    with pytest.raises(RuntimeError, match="Run valid task"):
        exec(_notebook_code("gpu4-10"), scope)
    assert scope["REQUEST_LEDGER"] == ledger
    assert scope["results"] == []



def test_request_json_uses_current_default_timeout_and_preserves_explicit_override(example):
    scope, _, target, _ = example
    calls = []

    def open_response(req, *, timeout):
        calls.append(timeout)
        response = BytesIO(b'{"status":"ok"}')
        response.status = 200
        return response

    scope["_OPENER"] = SimpleNamespace(open=open_response)
    scope["HTTP_TIMEOUT_SECONDS"] = 1
    assert scope["_request_json"](target, "GET", "/health") == (200, {"status": "ok"})
    scope["HTTP_TIMEOUT_SECONDS"] = 2
    assert scope["_request_json"](target, "GET", "/health") == (200, {"status": "ok"})
    scope["_request_json"](target, "GET", "/health", timeout=0.5)
    assert calls == [1, 2, 0.5]


def test_default_shared_gateway_four_model_preview_and_one_token_prompt(notebook_scope, monkeypatch):
    scope = notebook_scope
    targets = [{**t, "base_url": "https://example.invalid"} for t in scope["selected_targets"]]
    assert len(targets) == 4
    assert all(t["expected_mode"] == "modal" and
               t["token_env"] == "LLM_TEXT_API_BEARER_TOKEN" for t in targets)
    monkeypatch.delenv("LLM_TEXT_API_BEARER_TOKEN", raising=False)
    prompts = []
    monkeypatch.setattr(scope["getpass"], "getpass",
                        lambda prompt: prompts.append(prompt) or "fixture-token")

    def request_json(target, method, path, **kwargs):
        assert method == "GET"
        if path == "/health":
            return 200, {"status": "ok", "mode": "modal"}
        assert target["_token"] == "fixture-token"
        return 200, {"model_id": target["model_id"], "quantization": target["reference_quantization"], "revision": target["reference_weight_revision"], "runtime": target["reference_backend"]}

    scope["_request_json"] = request_json
    prepared = scope["_preflight"](targets)
    assert len(prompts) == 1
    assert len(prepared) == 4


def test_parallel_batch_runs_four_distinct_models_and_keeps_independent_results(notebook_scope):
    from threading import Barrier, Lock
    scope = notebook_scope
    scope["BATCH_EXECUTION"] = "parallel"
    targets = [{**t, "base_url": "https://example.invalid", "_token": "fixture-token"}
               for t in scope["selected_targets"]]
    scope["_preflight"] = lambda targets: targets
    barrier = Barrier(4, timeout=5)
    lock = Lock()
    calls = []
    def request_json(target, method, path, payload=None, **kwargs):
        assert method == "POST"
        with lock:
            calls.append((payload["model"], payload["request_id"], kwargs["key"]))
        barrier.wait()
        model = target["model_id"]
        return 202, {"request_id": payload["request_id"], "job_id": str(scope["uuid"].uuid4()),
                     "kind": "generation", "status": "completed", "model_used": model,
                     "mock": False, "result": {"type": "text", "text": "fixture-" + model}}
    scope["_request_json"] = request_json
    rows = scope["_run_batch"](scope["CASES"][:1], targets)
    assert len(calls) == len(rows) == 4
    assert len({call[1] for call in calls}) == 4
    assert len({call[2] for call in calls}) == 4
    assert {row["model"] for row in rows} == {target["model_id"] for target in targets}
    assert all(row["status"] == "completed" for row in rows)
    replay = scope["_run_batch"](scope["CASES"][:1], targets)
    assert len(replay) == 4 and len(calls) == 4

@pytest.mark.parametrize(("reason", "assessment"), [
    ("stop", "natural_stop"), ("length", "truncated"),
    (None, "unknown"), ("other", "unknown"),
])
def test_finish_reason_does_not_reclassify_completed_job(example, reason, assessment):
    scope, case, target, response = example
    job = response("request")
    if reason is not None:
        job["result"]["finish_reason"] = reason
    job["metrics"] = {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30}
    row = scope["_extract_record"](case, target, "request", job, 2, "")
    assert row["status"] == row["job_status"] == "completed"
    assert row["finish_reason"] == reason
    assert row["answer_assessment"] == assessment
    assert row["total_tokens"] == 30
    assert row["answer"] == "Fixture answer"


@pytest.mark.parametrize("execution", ["sequential", "parallel"])
def test_multi_turn_uses_own_model_history_and_replays_same_requests(notebook_scope, execution):
    from uuid import uuid4
    scope = notebook_scope
    scope["COMPARISON_TYPE"] = "multi_turn"
    scope["BATCH_EXECUTION"] = execution
    scope["_preflight"] = lambda targets: targets
    targets = [{**target, "base_url": "https://example.invalid",
                "_token": "fixture"} for target in scope["TARGETS"]]
    cases = [{"id": f"turn-{i}", "turn": i, "prompt": prompt}
             for i, prompt in enumerate(scope["MULTI_TURN_PROMPTS"], 1)]
    calls = []
    def request_json(target, method, path, payload=None, **kwargs):
        assert method == "POST"
        model = target["model_id"]
        messages = payload["messages"]
        turn = (len(messages) + 1) // 2
        assert len(messages) == 2 * turn - 1
        assert [m["content"] for m in messages[1::2]] == [
            f"{model} answer {i}" for i in range(1, turn)]
        assert [m["content"] for m in messages[::2]] == list(scope["MULTI_TURN_PROMPTS"][:turn])
        calls.append((model, turn, payload["request_id"], kwargs["key"]))
        return 202, {"request_id": payload["request_id"], "job_id": str(uuid4()),
                     "kind": "generation", "status": "completed", "model_used": model,
                     "mock": False,
                     "runs": [{"attempt": 1, "model_used": model, "status": "completed",
                               "mock": False, "quantization": target["reference_quantization"],
                               "model_revision": target["reference_weight_revision"]}],
                     "metrics": {"backend": target["reference_backend"], "gpu": "L40S",
                                 "quantization": target["reference_quantization"],
                                 "model_revision": target["reference_weight_revision"]},
                     "result": {"type": "text", "finish_reason": "stop",
                                "text": f"{model} answer {turn}"}}
    scope["_request_json"] = request_json
    rows = scope["_run_batch"](cases, targets)
    assert len(rows) == len(calls) == 20
    assert len({call[2] for call in calls}) == len({call[3] for call in calls}) == 20
    replay = scope["_run_batch"](cases, targets)
    assert len(calls) == 20
    assert {r["request_id"] for r in rows} == {r["request_id"] for r in replay}


@pytest.mark.parametrize("execution", ["sequential", "parallel"])
@pytest.mark.parametrize("failure", ["truncated", "unverified", "mismatch"])
def test_multi_turn_invalid_answer_blocks_only_affected_model_when_continue(
    notebook_scope, execution, failure
):
    scope = notebook_scope
    scope["COMPARISON_TYPE"] = "multi_turn"
    scope["BATCH_EXECUTION"] = execution
    scope["STOP_ON_ERROR"] = False
    scope["_preflight"] = lambda targets: targets
    targets = scope["TARGETS"][:2]
    stopped_model = targets[0]["model_id"]
    calls = []
    def generate(case, target, *, retry_cutoff):
        model = target["model_id"]
        calls.append((model, case["turn"]))
        return {"case": case["id"], "model": model, "status": "completed",
                "answer_assessment": ("truncated" if model == stopped_model and failure == "truncated"
                                      else "natural_stop"),
                "runtime_identity_check": (failure if model == stopped_model and failure != "truncated"
                                           else "matched"),
                "answer": "fixture"}
    scope["_run_generation"] = generate
    cases = [{"id": f"turn-{i}", "turn": i, "prompt": str(i)} for i in range(1, 4)]
    rows = scope["_run_batch"](cases, targets)
    assert len(rows) == 4
    assert [turn for model, turn in calls if model == stopped_model] == [1]


def test_full_history_is_part_of_request_identity(example):
    scope, case, target, _ = example
    first = {**case, "messages": [{"role": "user", "content": "A"},
                                  {"role": "assistant", "content": "first"},
                                  {"role": "user", "content": case["prompt"]}]}
    second = {**first, "messages": [*first["messages"]]}
    second["messages"][1] = {"role": "assistant", "content": "second"}
    assert scope["_job_key"](first, target) != scope["_job_key"](second, target)

def test_runtime_provenance_comes_from_matching_completed_run(example):
    scope, case, target, response = example
    job = response("request")
    job["result"]["finish_reason"] = "stop"
    job["metrics"] = {"backend": "llama.cpp", "gpu": "L40S", "total_tokens": 23}
    job["runs"] = [{"attempt": 1, "model_used": target["model_id"],
                     "status": "completed", "mock": False,
                     "quantization": "Q8_0", "model_revision": "actual-revision"}]
    row = scope["_extract_record"](case, target, "request", job, None, "")
    assert row["status"] == "INVALID_RESULT"
    assert row["runtime_identity_check"] == "mismatch"
    assert row["runtime_backend"] == "llama.cpp"
    assert row["runtime_gpu"] == "L40S"
    assert row["runtime_quantization"] == "Q8_0"
    assert row["runtime_model_revision"] == "actual-revision"
    assert row["reference_quantization"] != row["runtime_quantization"]
    job["runs"][0]["model_used"] = "different-model"
    row = scope["_extract_record"](case, target, "request", job, None, "")
    assert row["runtime_model_revision"] is None
    assert row["runtime_quantization"] is None


def test_changed_gateway_config_requires_new_target_selection(notebook_scope, monkeypatch):
    scope = notebook_scope
    assert scope["_selection_is_current"]()
    monkeypatch.setenv("LLM_TEXT_API_BASE_URL", "https://new.example.invalid")
    assert not scope["_selection_is_current"]()


def test_multi_turn_preview_plans_twenty_without_network(notebook_scope, capsys):
    scope = notebook_scope
    scope["COMPARISON_TYPE"] = "multi_turn"
    exec(_notebook_code("gpu4-06"), scope)
    exec(_notebook_code("gpu4-10"), scope)
    assert len(scope["selected_cases"]) == 5
    assert len(scope["selected_targets"]) == 4
    assert "Planned jobs: 20" in capsys.readouterr().out
    assert not scope["REQUEST_LEDGER"] and not scope["results"]


def test_canonical_preview_plans_sixteen_jobs_without_network(notebook_scope):
    scope = notebook_scope
    assert len(scope["TARGETS"]) == 4
    assert [t["reference_quantization"] for t in scope["TARGETS"]] == [
        "UD-IQ4_XS", "Q8_0", "Q8_0", "Q8_0"
    ]
    assert len(scope["selected_cases"]) * len(scope["selected_targets"]) == 16
    assert scope["CONFIRMED_LIVE_JOB_COUNT"] == 0
    assert not scope["REQUEST_LEDGER"] and not scope["results"]


def test_live_requires_matching_planned_count_before_http(notebook_scope):
    scope = notebook_scope
    scope["RUN_LIVE_INFERENCE"] = True
    scope["CONFIRMED_LIVE_JOB_COUNT"] = 15
    def no_preflight(targets):
        pytest.fail("Preflight must not start before confirmation")
    scope["_preflight"] = no_preflight
    with pytest.raises(ValueError, match="Confirm 16"):
        exec(_notebook_code("gpu4-10"), scope)
    assert not scope["REQUEST_LEDGER"] and not scope["results"]


@pytest.mark.parametrize("field", ["quantization", "revision", "runtime"])
def test_preflight_rejects_catalog_mismatch(example, monkeypatch, field):
    scope, case, target, _ = example
    calls = []
    monkeypatch.setenv(target["token_env"], "fixture-token")

    def request_json(target, method, path, **kwargs):
        calls.append((method, path))
        assert method == "GET"
        if path == "/health":
            return 200, {"status": "ok", "mode": "modal"}
        detail = {"model_id": target["model_id"],
                  "quantization": target["reference_quantization"],
                  "revision": target["reference_weight_revision"],
                  "runtime": target["reference_backend"]}
        detail[field] = "different"
        return 200, detail

    scope["_request_json"] = request_json
    with pytest.raises(RuntimeError, match="Model configuration mismatch"):
        scope["_run_batch"]([case], [target])
    assert len(calls) == 2 and not scope["REQUEST_LEDGER"]


@pytest.mark.parametrize("original_id", ["ornith_1_5_35b_a3b_q8", "nanbeige4_3_33b_q8"])
def test_retired_model_ids_are_get_only(notebook_scope, monkeypatch, original_id):
    scope = notebook_scope
    assert original_id not in {t["model_id"] for t in scope["TARGETS"]}
    scope["TARGETS"] = [{**t, "base_url": "https://example.invalid"} for t in scope["TARGETS"]]
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", "fixture-token")
    request_id = "8b84d0a7-6504-4b87-8ac1-6bb1eab3e753"
    calls = []

    def request_json(target, method, path, **kwargs):
        calls.append((method, path))
        assert target["model_id"] == original_id
        return 200, {"request_id": request_id, "model_used": original_id,
                     "kind": "generation", "status": "execution_uncertain",
                     "job_id": "4ef5e21b-9c1f-4a26-bf5c-ed3a2307ea16"}

    scope["_request_json"] = request_json
    assert scope["_lookup_saved_request"](request_id, original_id)["status"] == "execution_uncertain"
    assert calls == [("GET", "/v1/jobs/by-request/" + request_id)]
    assert not scope["REQUEST_LEDGER"]


def test_runtime_identity_missing_vs_matched(example):
    scope, case, target, response = example
    job = response("request")
    row = scope["_extract_record"](case, target, "request", job, None, "")
    assert row["runtime_identity_check"] == "unverified"
    quant = target["reference_quantization"]
    revision = target["reference_weight_revision"]
    job["runs"] = [{"attempt": 1, "model_used": target["model_id"], "status": "completed",
                    "mock": False, "quantization": quant, "model_revision": revision}]
    job["metrics"] = {"backend": target["reference_backend"], "gpu": "L40S",
                      "quantization": quant, "model_revision": revision}
    row = scope["_extract_record"](case, target, "request", job, None, "")
    assert row["runtime_identity_check"] == "matched"
    assert row["status"] == "completed"
    job["metrics"]["gpu"] = "different"
    row = scope["_extract_record"](case, target, "request", job, None, "")
    assert row["runtime_identity_check"] == "mismatch"
    assert row["status"] == "INVALID_RESULT"


def test_comparison_overview_groups_actual_answers_and_escapes_html(example):
    scope, case, target, response = example
    job = response("fixture-request")
    job["result"]["text"] = "<script>alert(1)</script>"
    row = scope["_extract_record"](case, target, job["request_id"], job, 1, "")
    other = {**row, "model": "second-model", "answer": "Independent answer"}
    view = scope["_comparison_overview_html"]([row, other])
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in view
    assert "<script>" not in view
    assert "Independent answer" in view
    assert case["reference"] in view
    assert "Unavailable" in view


def test_dialogue_overview_does_not_score_semantic_accuracy(example):
    scope, case, target, response = example
    row = scope["_extract_record"](case, target, "fixture-request", response("fixture-request"), 1, "")
    matched = {**row, "turn": 2, "status": "completed",
               "answer_assessment": "natural_stop", "runtime_identity_check": "matched"}
    unknown = {**matched, "turn": 4, "runtime_identity_check": "unverified"}
    view = scope["_comparison_overview_html"]([matched, unknown])
    assert "Multi-turn summary" in view and "1/5" in view
    assert "Not scored" in view


@pytest.mark.parametrize("value", [True, False, 0, -0.1, 1.1, float("nan"), float("inf"), "0.5", None, 10**1000])
def test_top_p_invalid_never_reaches_network(example, value):
    scope, case, target, _ = example
    scope["TOP_P"] = value

    def no_request(*args, **kwargs):
        pytest.fail("Invalid TOP_P reached network or preflight")

    scope["_request_json"] = no_request
    scope["_preflight"] = no_request
    with pytest.raises(ValueError, match="TOP_P"):
        scope["_run_generation"](case, target)
    with pytest.raises(ValueError, match="TOP_P"):
        scope["_run_batch"]([case], [target])
    assert not scope["REQUEST_LEDGER"]


def test_top_p_preserves_default_key_and_requires_deliberate_new_experiment(example):
    scope, case, target, response = example
    calls = []

    def fake_request(_target, method, path, payload=None, **kwargs):
        assert method == "POST"
        calls.append((payload, kwargs["key"]))
        return 202, response(payload["request_id"])

    scope["_request_json"] = fake_request
    original = scope["_job_key"](case, target)
    assert len(original) == 8
    scope["TOP_P"] = 1
    assert scope["_job_key"](case, target) == original
    first = scope["_run_generation"](case, target)
    assert calls[0][0]["model_config"]["top_p"] == 1
    assert scope["_run_generation"](case, target)["request_id"] == first["request_id"]
    assert len(calls) == 1
    scope["TOP_P"] = 0.75
    assert scope["_job_key"](case, target) != original
    with pytest.raises(RuntimeError, match="COMPARISON_RUN_ID"):
        scope["_run_generation"](case, target)
    assert len(calls) == 1
    scope["COMPARISON_RUN_ID"] = "explicit-new-experiment"
    second = scope["_run_generation"](case, target)
    assert second["top_p"] == 0.75
    assert calls[1][0]["model_config"]["top_p"] == 0.75
    assert second["request_id"] != first["request_id"]
    assert calls[0][1] != calls[1][1]


def test_custom_dialogue_has_dynamic_denominator_and_no_default_reference(example):
    scope, case, target, response = example
    scope["MULTI_TURN_PROMPTS"] = ("Tell a joke.", "Explain the joke.")
    row = scope["_extract_record"](case, target, "request", response("request"), 1, "")
    row.update(turn=2, status="completed", answer_assessment="natural_stop",
               runtime_identity_check="matched")
    view = scope["_comparison_overview_html"]([row])
    assert "1/2" in view and "1/5" not in view
    assert "Explain the joke." in view and "Not scored" in view
    scope["CUSTOM_TURN_RUBRIC"] = {2: ("Expected <explanation>", 2)}
    view = scope["_comparison_overview_html"]([row])
    assert "Expected &lt;explanation&gt;" in view
    assert "Turn 2 (2)" in view


def test_manual_dialogue_score_is_local_partial_and_bound_to_results(example):
    scope, case, target, response = example
    row = scope["_extract_record"](case, target, "request", response("request"), 1, "")
    row.update(turn=2, status="completed", answer_assessment="natural_stop",
               runtime_identity_check="matched")
    records = [row, {**row, "turn": 4, "request_id": "r4"},
               {**row, "turn": 5, "request_id": "r5"}]
    model = row["model"]
    key = scope["_assessment_key"](records)
    score = scope["_manual_dialogue_scores"](records, key, {model: {2: 4}})
    assert score[0]["scores"] == {2: 4, 4: None, 5: None}
    assert score[0]["total"] is None and score[0]["maximum"] == 10
    score = scope["_manual_dialogue_scores"](records, key, {model: {2: 4, 4: 2, 5: 3}})
    assert score[0]["total"] == 9
    records[0]["answer"] = "A changed result"
    with pytest.raises(ValueError, match="stale"):
        scope["_manual_dialogue_scores"](records, key, {model: {2: 4}})
    assert not scope["REQUEST_LEDGER"]


@pytest.mark.parametrize("points", [True, -1, 5])
def test_manual_dialogue_score_rejects_invalid_points(example, points):
    scope, case, target, response = example
    row = scope["_extract_record"](case, target, "request", response("request"), 1, "")
    row.update(turn=2, status="completed", answer_assessment="natural_stop",
               runtime_identity_check="matched")
    with pytest.raises(ValueError, match="within rubric"):
        scope["_manual_dialogue_scores"]([row], scope["_assessment_key"]([row]),
                                          {row["model"]: {2: points}})


def test_manual_dialogue_score_rejects_unverified_or_missing_answer(example):
    scope, case, target, response = example
    row = scope["_extract_record"](case, target, "request", response("request"), 1, "")
    row.update(turn=2, status="completed", answer_assessment="natural_stop",
               runtime_identity_check="unverified")
    with pytest.raises(ValueError, match="verified answer"):
        scope["_manual_dialogue_scores"]([row], scope["_assessment_key"]([row]),
                                          {row["model"]: {2: 0}})
    row["runtime_identity_check"] = "matched"
    with pytest.raises(ValueError, match="verified answer"):
        scope["_manual_dialogue_scores"]([row], scope["_assessment_key"]([row]),
                                          {row["model"]: {4: 0}})


@pytest.mark.parametrize("rubric", [{3: ("Not a turn", 2)}, {2: ("OK", 0)}])
def test_custom_rubric_validation(notebook_scope, rubric):
    notebook_scope["MULTI_TURN_PROMPTS"] = ("First", "Second")
    notebook_scope["CUSTOM_TURN_RUBRIC"] = rubric
    with pytest.raises(ValueError, match="Invalid custom turn rubric"):
        notebook_scope["_dialogue_rubric"]()


def test_default_manual_cell_is_offline_and_has_no_scores(notebook_scope):
    assert notebook_scope["manual_assessment"] == []
    assert notebook_scope["MANUAL_ASSESSMENT_KEY"] == ""
    assert notebook_scope["MANUAL_TURN_SCORES"] == {}
    assert notebook_scope["REQUEST_LEDGER"] == {}


def test_both_preview_plans_36_without_network(notebook_scope, capsys):
    scope = notebook_scope
    scope["COMPARISON_TYPE"] = "both"
    exec(_notebook_code("gpu4-06"), scope)
    exec(_notebook_code("gpu4-10"), scope)
    assert len(scope["selected_cases"]) == 9
    assert len(scope["selected_targets"]) == 4
    assert "Planned jobs: 36" in capsys.readouterr().out
    assert not scope["REQUEST_LEDGER"] and not scope["results"]


def test_both_requires_total_count_before_preflight(notebook_scope):
    scope = notebook_scope
    scope.update(COMPARISON_TYPE="both", RUN_LIVE_INFERENCE=True,
                 CONFIRMED_LIVE_JOB_COUNT=16)
    exec(_notebook_code("gpu4-06"), scope)
    scope["_preflight"] = lambda targets: pytest.fail("Unexpected preflight")
    with pytest.raises(ValueError, match="Confirm 36"):
        exec(_notebook_code("gpu4-10"), scope)
    assert not scope["REQUEST_LEDGER"]


@pytest.mark.parametrize("execution", ["sequential", "parallel"])
def test_both_full_batch_isolated_history_replay_and_export(notebook_scope, execution, tmp_path):
    from uuid import uuid4
    scope = notebook_scope
    scope.update(COMPARISON_TYPE="both", BATCH_EXECUTION=execution,
                 RUN_LIVE_INFERENCE=True, CONFIRMED_LIVE_JOB_COUNT=36)
    exec(_notebook_code("gpu4-06"), scope)
    scope["_preflight"] = lambda targets: [
        {**t, "base_url": "https://example.invalid", "_token": "fixture"} for t in targets
    ]
    calls = []
    def request_json(target, method, path, payload=None, **kwargs):
        assert method == "POST"
        model = target["model_id"]
        messages = payload["messages"]
        dialogue = messages[0]["content"] == scope["MULTI_TURN_PROMPTS"][0]
        turn = (len(messages) + 1) // 2
        if dialogue:
            assert [m["content"] for m in messages[::2]] == list(scope["MULTI_TURN_PROMPTS"][:turn])
            assert [m["content"] for m in messages[1::2]] == [
                f"{model} dialogue {i}" for i in range(1, turn)]
            answer = f"{model} dialogue {turn}"
        else:
            assert len(messages) == 1
            answer = "Independent answer"
        calls.append((dialogue, payload["request_id"], kwargs["key"]))
        return 202, {"request_id": payload["request_id"], "job_id": str(uuid4()),
                     "kind": "generation", "status": "completed", "model_used": model,
                     "mock": False,
                     "runs": [{"attempt": 1, "model_used": model, "status": "completed",
                               "mock": False, "quantization": target["reference_quantization"],
                               "model_revision": target["reference_weight_revision"]}],
                     "metrics": {"backend": target["reference_backend"], "gpu": "L40S",
                                 "quantization": target["reference_quantization"],
                                 "model_revision": target["reference_weight_revision"]},
                     "result": {"type": "text", "finish_reason": "stop", "text": answer}}
    scope["_request_json"] = request_json
    exec(_notebook_code("gpu4-10"), scope)
    assert scope["BATCH_STATE"] == "completed"
    assert len(scope["results"]) == len(calls) == 36
    expected_phases = ([False] * 4 + [True] * 5) * 4 if execution == "sequential" else [False] * 16 + [True] * 20
    assert [c[0] for c in calls] == expected_phases
    if execution == "sequential":
        assert [r["model"] for r in scope["results"]] == [
            model for model in scope["SELECTED_MODELS"] for _ in range(9)
        ]
    assert len({c[1] for c in calls}) == len({c[2] for c in calls}) == 36
    first_ids = {r["request_id"] for r in scope["results"]}
    assert {r["result_source"] for r in scope["results"]} == {"new_submission"}
    scope.update(EXPORT_METRICS_CSV=True, METRICS_CSV_PATH=str(tmp_path / "both.csv"))
    exec(_notebook_code("gpu4-14"), scope)
    with (tmp_path / "both.csv").open() as handle:
        fresh = list(csv.DictReader(handle))
    assert len(fresh) == 36 and {r["batch_result_type"] for r in fresh} == {"fresh"}
    assert {r["result_source"] for r in fresh} == {"new_submission"}
    exec(_notebook_code("gpu4-10"), scope)
    assert len(calls) == 36
    assert {r["request_id"] for r in scope["results"]} == first_ids
    views = []
    scope.update(display=lambda value, **kwargs: views.append(value["text/html"] if isinstance(value, dict) else value), HTML=lambda value: value)
    exec(_notebook_code("gpu4-12"), scope)
    assert len(views) == 5
    assert "36/36" in views[0] and "16 / 20" in views[0]
    assert "16/16" in views[1] and "20/20" in views[3]
    assert "Independent answer" in views[2] and "Independent answer" not in views[4]
    assert "Blue Cedar 482" not in views[2] and "Blue Cedar 482" in views[4]
    key = scope["_assessment_key"](scope["results"])
    scores = {scope["SELECTED_MODELS"][0]: {2: 4, 4: 2, 5: 3}}
    cell = _notebook_code("gpu-manual-score").replace('MANUAL_ASSESSMENT_KEY = ""', f'MANUAL_ASSESSMENT_KEY = {key!r}').replace("MANUAL_TURN_SCORES = {}", f"MANUAL_TURN_SCORES = {scores!r}")
    exec(cell, scope)
    assert next(r for r in scope["manual_assessment"] if r["model"] in scores)["total"] == 9
    scope.update(EXPORT_METRICS_CSV=True, METRICS_CSV_PATH=str(tmp_path / "both.csv"))
    exec(_notebook_code("gpu4-14"), scope)
    with (tmp_path / "both.resumed.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 36
    assert {r["batch_result_type"] for r in rows} == {"resumed"}
    assert {r["result_source"] for r in rows} == {"cached_ledger"}
    assert (tmp_path / "both.csv").is_file()
    assert sum(not r["turn"] for r in rows) == 16
    assert sum(bool(r["turn"]) for r in rows) == 20
    assert not any(c in rows[0] for c in ("answer", "request_id", "base_url"))
    scope["MULTI_TURN_PROMPTS"] = ("Changed conversation",)
    assert not scope["_results_match_config"]()
    scope["METRICS_CSV_PATH"] = str(tmp_path / "stale.csv")
    with pytest.raises(RuntimeError, match="Configuration changed"):
        exec(_notebook_code("gpu4-14"), scope)


@pytest.mark.parametrize("execution", ["sequential", "parallel"])
@pytest.mark.parametrize("stop", [True, False])
def test_both_stop_policy_across_phases(notebook_scope, execution, stop):
    scope = notebook_scope
    scope.update(COMPARISON_TYPE="both", BATCH_EXECUTION=execution, STOP_ON_ERROR=stop)
    scope["_preflight"] = lambda targets: targets
    targets = scope["TARGETS"][:2]
    cases = [scope["CASES"][0], {"id": "turn-01", "turn": 1, "prompt": "Hello"}]
    calls = []
    def generate(case, target, *, retry_cutoff):
        calls.append(case["id"])
        failed = "turn" not in case and target == targets[0]
        return {"case": case["id"], "model": target["model_id"], "turn": case.get("turn"),
                "status": "failed" if failed else "completed", "request_id": "fixture",
                "error": "fixture" if failed else "", "answer_assessment": "natural_stop",
                "runtime_identity_check": "matched", "answer": "fixture"}
    scope["_run_generation"] = generate
    rows = scope["_run_batch"](cases, targets)
    assert ("turn-01" in calls) is (not stop)
    assert len(rows) == (4 if not stop else (1 if execution == "sequential" else 2))


@pytest.mark.parametrize("provider", ["colab", "kaggle"])
def test_unified_config_provider_and_preview(notebook_scope, monkeypatch, provider):
    import sys
    from types import ModuleType

    scope = notebook_scope
    names = ("LLM_TEXT_API_BASE_URL", "LLM_TEXT_API_BEARER_TOKEN")
    for name in names:
        monkeypatch.delenv(name, raising=False)
    values = {names[0]: "https://example.invalid", names[1]: "fixture-only"}
    calls = []

    def read(name):
        calls.append(name)
        return values[name]

    colab = ModuleType("google.colab")
    colab.userdata = SimpleNamespace(get=read)
    kaggle = ModuleType("kaggle_secrets")
    kaggle.UserSecretsClient = lambda: SimpleNamespace(get_secret=read)
    monkeypatch.setitem(sys.modules, "google.colab", colab)
    monkeypatch.setitem(sys.modules, "kaggle_secrets", kaggle)
    scope["SECRET_PROVIDER"] = provider
    assert [scope["_configured_value"](n) for n in names] == ["", ""]
    assert calls == []
    scope["RUN_CONNECTION_PREFLIGHT"] = True
    assert [scope["_configured_value"](n) for n in names] == list(values.values())
    assert calls == list(names)
    monkeypatch.setenv(names[0], "https://override.example.invalid")
    assert scope["_configured_value"](names[0]) == "https://override.example.invalid"
    assert calls == list(names)


def test_connection_preflight_never_submits_and_retains_no_results(notebook_scope, monkeypatch, capsys):
    scope = notebook_scope
    monkeypatch.setenv("LLM_TEXT_API_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", "fixture-only")
    scope["RUN_CONNECTION_PREFLIGHT"] = True
    exec(_notebook_code("gpu4-06"), scope)
    calls = []

    def http(target, method, path, **kwargs):
        assert method == "GET"
        calls.append(path)
        if path == "/health":
            return 200, {"status": "ok", "mode": "modal"}
        assert path == "/v1/models/" + target["model_id"]
        assert target["_token"] == "fixture-only"
        return 200, {"model_id": target["model_id"],
                     "quantization": target["reference_quantization"],
                     "revision": target["reference_weight_revision"],
                     "runtime": target["reference_backend"]}

    scope["_request_json"] = http
    exec(_notebook_code("gpu4-10"), scope)
    assert calls == ["/health", *["/v1/models/" + t["model_id"] for t in scope["selected_targets"]]]
    assert "GET_ONLY_PREFLIGHT PASS (4/4)" in capsys.readouterr().out
    assert scope["BATCH_STATE"] == "preflight_passed"
    assert not scope["results"] and not scope["REQUEST_LEDGER"]
    assert "checked_targets" not in scope


@pytest.mark.parametrize("other", ["RUN_LIVE_INFERENCE", "RUN_SAVED_REQUEST_LOOKUP"])
def test_preflight_mode_conflicts_before_network(notebook_scope, other):
    scope = notebook_scope
    scope["RUN_CONNECTION_PREFLIGHT"] = True
    scope[other] = True
    with pytest.raises(ValueError, match="mutually exclusive"):
        exec(_notebook_code("gpu4-06"), scope)


def test_preflight_detects_changed_gateway(notebook_scope, monkeypatch):
    scope = notebook_scope
    scope["RUN_CONNECTION_PREFLIGHT"] = True
    monkeypatch.setenv("LLM_TEXT_API_BASE_URL", "https://example.invalid")
    exec(_notebook_code("gpu4-06"), scope)
    monkeypatch.setenv("LLM_TEXT_API_BASE_URL", "https://changed.example.invalid")
    with pytest.raises(RuntimeError, match="target selection"):
        exec(_notebook_code("gpu4-10"), scope)
    assert scope["BATCH_STATE"] == "preflight_blocked"
    assert not scope["results"] and not scope["REQUEST_LEDGER"]


def test_connection_preflight_rejects_wrong_identity(notebook_scope, monkeypatch, capsys):
    scope = notebook_scope
    scope["RUN_CONNECTION_PREFLIGHT"] = True
    monkeypatch.setenv("LLM_TEXT_API_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", "fixture-only")
    exec(_notebook_code("gpu4-06"), scope)

    def http(target, method, path, **kwargs):
        assert method == "GET"
        if path == "/health":
            return 200, {"status": "ok", "mode": "modal"}
        return 200, {"model_id": target["model_id"], "quantization": "wrong"}

    scope["_request_json"] = http
    with pytest.raises(RuntimeError, match="configuration mismatch"):
        exec(_notebook_code("gpu4-10"), scope)
    assert "GET_ONLY_PREFLIGHT PASS" not in capsys.readouterr().out
    assert scope["BATCH_STATE"] == "preflight_blocked"
    assert not scope["REQUEST_LEDGER"]


@pytest.mark.parametrize("provider", ["colab", "kaggle"])
def test_missing_provider_value_is_sanitized(notebook_scope, monkeypatch, provider):
    import sys
    from types import ModuleType

    scope = notebook_scope
    name = "LLM_TEXT_API_BASE_URL"
    monkeypatch.delenv(name, raising=False)
    colab = ModuleType("google.colab")
    colab.userdata = SimpleNamespace(get=lambda name: "")
    kaggle = ModuleType("kaggle_secrets")
    kaggle.UserSecretsClient = lambda: SimpleNamespace(get_secret=lambda name: "")
    monkeypatch.setitem(sys.modules, "google.colab", colab)
    monkeypatch.setitem(sys.modules, "kaggle_secrets", kaggle)
    scope["SECRET_PROVIDER"] = provider
    scope["RUN_CONNECTION_PREFLIGHT"] = True
    assert scope["_configured_value"](name) == ""


@pytest.mark.parametrize("oversized", [False, True])
def test_request_json_bounds_successful_response_reads(example, oversized):
    scope, _, target, _ = example
    scope["_MAX_RESPONSE_BYTES"] = 32
    reads = []
    payload = b'{"status":"ok"}' + b" " * (40 if oversized else 0)

    class Response(BytesIO):
        status = 200

        def read(self, size=-1):
            reads.append(size)
            return super().read(size)

    response = Response(payload)
    scope["_OPENER"] = SimpleNamespace(open=lambda *a, **kw: response)
    if oversized:
        with pytest.raises(ValueError, match="exceeds 16 MiB"):
            scope["_request_json"](target, "GET", "/health")
    else:
        assert scope["_request_json"](target, "GET", "/health") == (200, {"status": "ok"})
    assert reads == [33]
    assert response.closed


def test_oversized_post_response_recovers_original_job_by_get(example):
    scope, case, target, response = example
    scope["_MAX_RESPONSE_BYTES"] = 4096
    calls = []
    request_id = None

    def open_response(req, *, timeout):
        nonlocal request_id
        calls.append(req.get_method())
        if req.get_method() == "POST":
            request_id = json.loads(req.data)["request_id"]
            body = BytesIO(b" " * 4097)
            body.status = 202
            return body
        assert req.full_url.endswith("/" + request_id)
        body = BytesIO(json.dumps(response(request_id)).encode())
        body.status = 200
        return body

    scope["_OPENER"] = SimpleNamespace(open=open_response)
    row = scope["_run_generation"](case, target)
    assert row["status"] == "completed"
    assert row["request_id"] == request_id
    assert scope["_run_generation"](case, target)["request_id"] == request_id
    assert calls == ["POST", "GET"]


def test_custom_case_count_and_prompt_work_without_external_data(example, monkeypatch, tmp_path):
    scope, _, target, response = example
    monkeypatch.chdir(tmp_path)
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cases_cell = next(cell for cell in notebook["cells"] if cell["id"] == "gpu4-04")
    source = "".join(cases_cell["source"])
    custom = [{"id": "custom", "label": "Custom", "prompt": "Explain custom workload"}]
    start = source.index("CASES = [")
    end = source.index("# Invalidate display", start)
    exec(compile(source[:start] + "CASES = " + repr(custom) + "\n\n" + source[end:],
                 "custom_cases", "exec"), scope)
    scope["SELECTED_CASES"] = ("custom",)
    assert scope["_comparison_cases"]() == custom
    calls = []
    monkeypatch.setenv(target["token_env"], "test-bearer")

    def request_json(prepared, method, path, payload=None, **kwargs):
        calls.append((method, path))
        if path == "/health":
            return 200, {"status": "ok", "mode": target["expected_mode"]}
        if method == "GET":
            return 200, {"model_id": target["model_id"],
                         "quantization": target["reference_quantization"],
                         "revision": target["reference_weight_revision"],
                         "runtime": target["reference_backend"]}
        assert "Explain custom workload" in json.dumps(payload)
        reply = response(payload["request_id"])
        reply["result"]["text"] = "New response from the configured gateway"
        return 202, reply

    scope["_request_json"] = request_json
    rows = scope["_run_batch"](custom, [target])
    assert len(rows) == 1 and rows[0]["status"] == "completed"
    assert "New response from the configured gateway" in scope["_comparison_overview_html"](rows)
    assert calls[-1] == ("POST", "/v1/jobs/generations")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("provider", ["kaggle", "colab", "environment"])
def test_auto_secret_provider_detection(notebook_scope, monkeypatch, provider):
    import sys
    from types import ModuleType

    scope = notebook_scope
    names = ("LLM_TEXT_API_BASE_URL", "LLM_TEXT_API_BEARER_TOKEN")
    for name in names:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(sys.modules, "kaggle_secrets", None)
    monkeypatch.setitem(sys.modules, "google.colab", None)
    calls = []
    values = dict(zip(names, ("https://example.invalid", "test-only")))
    def read(name):
        calls.append(name)
        return values[name]

    if provider == "kaggle":
        module = ModuleType("kaggle_secrets")
        module.UserSecretsClient = lambda: SimpleNamespace(get_secret=read)
        monkeypatch.setitem(sys.modules, "kaggle_secrets", module)
    elif provider == "colab":
        module = ModuleType("google.colab")
        module.userdata = SimpleNamespace(get=read)
        monkeypatch.setitem(sys.modules, "google.colab", module)
    assert scope["SECRET_PROVIDER"] == "auto"
    assert [scope["_configured_value"](name) for name in names] == ["", ""]
    assert not calls
    scope["RUN_CONNECTION_PREFLIGHT"] = True
    expected = list(values.values()) if provider != "environment" else ["", ""]
    assert [scope["_configured_value"](name) for name in names] == expected
    assert calls == (list(names) if provider != "environment" else [])
    monkeypatch.setenv(names[0], "https://override.example.invalid")
    assert scope["_configured_value"](names[0]) == "https://override.example.invalid"


def test_auto_denied_secret_does_not_fall_through(notebook_scope, monkeypatch):
    import sys
    from types import ModuleType

    scope = notebook_scope
    name = "LLM_TEXT_API_BASE_URL"
    monkeypatch.delenv(name, raising=False)
    calls = []
    def denied(name):
        calls.append("kaggle")
        raise PermissionError("private provider detail")
    kaggle = ModuleType("kaggle_secrets")
    kaggle.UserSecretsClient = lambda: SimpleNamespace(get_secret=denied)
    colab = ModuleType("google.colab")
    colab.userdata = SimpleNamespace(get=lambda name: calls.append("colab") or "fallback")
    monkeypatch.setitem(sys.modules, "kaggle_secrets", kaggle)
    monkeypatch.setitem(sys.modules, "google.colab", colab)
    scope["RUN_CONNECTION_PREFLIGHT"] = True
    assert scope["_configured_value"](name) == ""
    assert calls == ["kaggle"]


def test_replaced_single_turn_prompt_blocks_stale_results_and_submission(example, tmp_path, capsys):
    scope = _complete_fixture_batch(example)
    ledger = dict(scope["REQUEST_LEDGER"])
    original = scope["selected_cases"][0]
    scope["CASES"] = [
        {**case, "prompt": "A replacement prompt"} if case["id"] == original["id"] else case
        for case in scope["CASES"]
    ]
    assert not scope["_selection_is_current"]()
    assert not scope["_results_match_config"]()
    exec(_notebook_code("gpu4-12"), scope)
    assert "Configuration changed; rerun the batch" in capsys.readouterr().out
    scope["EXPORT_METRICS_CSV"] = True
    scope["METRICS_CSV_PATH"] = str(tmp_path / "stale.csv")
    with pytest.raises(RuntimeError, match="Configuration changed"):
        exec(_notebook_code("gpu4-14"), scope)
    assert not (tmp_path / "stale.csv").exists()
    scope["_preflight"] = lambda targets: pytest.fail("Stale selection reached preflight")
    with pytest.raises(RuntimeError, match="Run valid task"):
        exec(_notebook_code("gpu4-10"), scope)
    assert scope["REQUEST_LEDGER"] == ledger
    assert scope["results"] == []
    exec(_notebook_code("gpu4-06"), scope)
    assert scope["_selection_is_current"]()
    assert scope["selected_cases"][0]["prompt"] == "A replacement prompt"


@pytest.mark.parametrize("language, expected", [("en", "Remote gateways require HTTPS"), ("vi", "Gateway từ xa phải dùng HTTPS")])
def test_locale_specific_validation(notebook_scope, language, expected):
    notebook_scope["DISPLAY_LANGUAGE"] = language
    with pytest.raises(ValueError, match=expected):
        notebook_scope["_safe_base_url"]("http://example.invalid")
    assert notebook_scope["_LLM_EN_MESSAGES"].keys() == notebook_scope["_LLM_VI_MESSAGES"].keys()


@pytest.mark.parametrize(("provider", "language"), [
    ("auto", "en"), ("environment", "en"), ("kaggle", "vi"),
    ("colab", "en"), ("prompt", "vi"), ("stored", "en"),
])
def test_missing_credentials_hidden_prompt_full_live_notebook(
    monkeypatch, tmp_path, capsys, provider, language
):
    import sys
    from types import ModuleType
    from uuid import uuid4

    monkeypatch.chdir(tmp_path)
    for name in ("LLM_TEXT_API_BASE_URL", "LLM_TEXT_API_BEARER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    def denied(name):
        raise RuntimeError("fixture provider private detail")
    kg = ModuleType("kaggle_secrets")
    kg.UserSecretsClient = lambda: SimpleNamespace(get_secret=denied)
    co = ModuleType("google.colab")
    co.userdata = SimpleNamespace(get=denied)
    monkeypatch.setitem(sys.modules, "kaggle_secrets", kg)
    monkeypatch.setitem(sys.modules, "google.colab", co)
    url, token = "https://private-fixture.invalid", "private-fixture-token"
    stored = provider == "stored"
    if stored:
        monkeypatch.setenv("LLM_TEXT_API_BASE_URL", url)
        monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", token)
        provider = "auto"
    expected_prompts = 0 if stored else 2
    values = iter([url, token])
    prompts, calls, views = [], [], []
    import getpass
    monkeypatch.setattr(getpass, "getpass", lambda label: prompts.append(label) or next(values))
    monkeypatch.setattr("socket.socket.connect", lambda *a, **k: pytest.fail("Unexpected real socket"))
    scope = {}
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    def fake_http(target, method, path, payload=None, **kwargs):
        assert target["base_url"] == url
        calls.append((method, path))
        if path == "/health":
            return 200, {"status": "ok", "mode": "modal"}
        assert target["_token"] == token
        if method == "GET":
            return 200, {"model_id": target["model_id"],
                         "quantization": target["reference_quantization"],
                         "revision": target["reference_weight_revision"],
                         "runtime": target["reference_backend"]}
        assert method == "POST"
        model = target["model_id"]
        return 202, {"request_id": payload["request_id"], "job_id": str(uuid4()),
                     "kind": "generation", "status": "completed", "model_used": model,
                     "mock": False,
                     "runs": [{"attempt": 1, "model_used": model, "status": "completed",
                               "mock": False, "quantization": target["reference_quantization"],
                               "model_revision": target["reference_weight_revision"]}],
                     "metrics": {"backend": target["reference_backend"], "gpu": "L40S",
                                 "quantization": target["reference_quantization"],
                                 "model_revision": target["reference_weight_revision"]},
                     "result": {"type": "text", "finish_reason": "stop", "text": "Fixture only"}}
    for cell in notebook["cells"]:
        if cell["cell_type"] != "code":
            continue
        source = "".join(cell["source"])
        if cell["id"] == "gpu4-02":
            source = source.replace('RUN_MODE = "preview"', 'RUN_MODE = "live"')
            source = source.replace('SECRET_PROVIDER = "auto"', f'SECRET_PROVIDER = "{provider}"')
            source = source.replace('DISPLAY_LANGUAGE = "en"', f'DISPLAY_LANGUAGE = "{language}"')
            source = source.replace('COMPARISON_TYPE = "single_turn"', 'COMPARISON_TYPE = "both"')
            source = source.replace("EXPORT_METRICS_CSV = False", "EXPORT_METRICS_CSV = True")
        exec(compile(source, cell["id"], "exec"), scope)
        if cell["id"] == "gpu4-08":
            scope["_request_json"] = fake_http
        if cell["id"] == "gpu4-setup":
            scope.update(HTML=lambda value: value, display=lambda value, **kwargs: views.append(value["text/html"] if isinstance(value, dict) else value))
    assert len(prompts) == expected_prompts
    if not stored:
        assert ("API Base URL" if language == "en" else "URL API") in prompts[0]
    assert scope["BATCH_STATE"] == "completed"
    assert len(scope["results"]) == 36
    assert [m for m, _ in calls].count("POST") == 36
    assert [m for m, _ in calls[:5]] == ["GET"] * 5
    assert scope["_results_match_config"]()
    assert len(views) >= 2
    with (tmp_path / "gpu_comparison_metrics.csv").open() as f:
        assert len(list(csv.DictReader(f))) == 36
    exec(_notebook_code("gpu4-06"), scope)
    exec(_notebook_code("gpu4-10"), scope)
    assert len(prompts) == expected_prompts
    assert [m for m, _ in calls].count("POST") == 36
    public = capsys.readouterr().out + str(views) + (tmp_path / "gpu_comparison_metrics.csv").read_text()
    assert all(secret not in public for secret in (url, token, "fixture provider private detail"))


@pytest.mark.parametrize("status", [401, 403])
def test_bad_prompted_token_blocks_post_and_can_be_reentered(notebook_scope, monkeypatch, status):
    scope = notebook_scope
    scope.update(RUN_MODE="live", RUN_LIVE_INFERENCE=True, SECRET_PROVIDER="prompt")
    url = "https://private-fixture.invalid"
    vals = iter([url, "bad-token", "corrected-token"])
    monkeypatch.setattr(scope["getpass"], "getpass", lambda label: next(vals))
    assert scope["_gateway_configuration"](prompt=True)[1] == url
    target = {**scope["TARGETS"][0], "base_url": url}
    calls = []
    def fail_auth(target, method, path, **kwargs):
        calls.append(method)
        assert method == "GET"
        return (200, {"status": "ok", "mode": "modal"}) if path == "/health" else (status, {})
    scope["_request_json"] = fail_auth
    with pytest.raises(RuntimeError):
        scope["_preflight"]([target])
    assert calls == ["GET", "GET"]
    assert scope["_credential_for"](target, "retry") == "corrected-token"


def test_preview_never_prompts_even_with_prompt_provider(notebook_scope, monkeypatch):
    scope = notebook_scope
    scope["SECRET_PROVIDER"] = "prompt"
    monkeypatch.setattr(scope["getpass"], "getpass", lambda *a: pytest.fail("Preview prompted"))
    assert scope["_gateway_configuration"](prompt=True) == ("prompt", "")


@pytest.mark.parametrize("value", ["", "http://example.invalid", "https://user:password@example.invalid"])
def test_missing_or_invalid_prompt_url_stops_before_token_and_http(notebook_scope, monkeypatch, value):
    scope = notebook_scope
    scope.update(RUN_MODE="live", RUN_LIVE_INFERENCE=True, SECRET_PROVIDER="prompt")
    prompts = []
    monkeypatch.setattr(scope["getpass"], "getpass", lambda label: prompts.append(label) or value)
    with pytest.raises(ValueError):
        exec(_notebook_code("gpu4-06"), scope)
    assert len(prompts) == 1
    assert (scope["SECRET_PROVIDER"], "url") not in scope["_PROMPT_CREDENTIALS"]
    assert not scope["REQUEST_LEDGER"]


def test_manually_entered_url_never_receives_ambient_token(notebook_scope, monkeypatch):
    scope = notebook_scope
    scope.update(RUN_MODE="live", RUN_LIVE_INFERENCE=True, SECRET_PROVIDER="environment")
    monkeypatch.delenv("LLM_TEXT_API_BASE_URL", raising=False)
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", "ambient-token")
    vals = iter(["https://example.invalid", "matching-manual-token"])
    monkeypatch.setattr(scope["getpass"], "getpass", lambda label: next(vals))
    exec(_notebook_code("gpu4-06"), scope)
    assert scope["_credential_for"](scope["selected_targets"][0], None) == "matching-manual-token"
    assert not scope["REQUEST_LEDGER"]


@pytest.mark.parametrize("language", ["en", "vi"])
def test_poll_progress_is_visible_before_each_http_and_until_completion(example, capsys, language):
    scope, case, target, response = example
    scope["DISPLAY_LANGUAGE"] = language
    delays, calls = [], []
    scope["time"] = SimpleNamespace(perf_counter=lambda: sum(delays), sleep=delays.append)
    scope["VERBOSE_POLLING"] = True
    scope["POLL_INTERVAL_SECONDS"] = 2
    scope["MAX_WAIT_SECONDS"] = 10
    seen = []
    def http(target, method, path, payload=None, **kwargs):
        log = capsys.readouterr().out
        seen.append(log)
        calls.append(method)
        if method == "POST":
            assert ("Submitting" if language == "en" else "Đang gửi") in log
            return 202, {**response(payload["request_id"]), "status": "queued"}
        assert ("Polling" if language == "en" else "Đang polling") in log
        request_id = path.rsplit("/", 1)[-1]
        job = response(request_id)
        if calls.count("GET") < 3:
            job["status"] = "running"
        return 200, job
    scope["_request_json"] = http
    row = scope["_run_generation"](case, target)
    log = "".join(seen) + capsys.readouterr().out
    assert row["status"] == "completed"
    assert calls == ["POST", "GET", "GET", "GET"] and delays == [2, 2]
    assert "queued" in log and "running" in log and "completed" in log
    assert ("remaining=" if language == "en" else "còn lại=") in log
    assert row["request_id"] in log
    assert target["base_url"] not in log and target["_token"] not in log


def test_total_batch_deadline_preserves_unresolved_id_and_blocks_new_post(example, capsys):
    scope, case, target, response = example
    delays, calls, rows = [], [], []
    scope["time"] = SimpleNamespace(perf_counter=lambda: sum(delays), sleep=delays.append)
    scope.update(MAX_BATCH_WAIT_SECONDS=5, MAX_WAIT_SECONDS=20,
                 HTTP_TIMEOUT_SECONDS=3, POLL_INTERVAL_SECONDS=2, STOP_ON_ERROR=False)
    scope["_preflight"] = lambda targets: targets
    def http(target, method, path, payload=None, **kwargs):
        calls.append(method)
        if method == "POST":
            assert kwargs["timeout"] == 3
            return 202, {**response(payload["request_id"]), "status": "queued"}
        request_id = path.rsplit("/", 1)[-1]
        return 200, {**response(request_id), "status": "running"}
    scope["_request_json"] = http
    with pytest.raises(TimeoutError, match="Batch wait limit"):
        scope["_run_batch"]([case, scope["CASES"][1]], [target], rows=rows)
    assert calls.count("POST") == 1
    assert delays == [2, 2, 1]
    assert len(rows) == 1 and rows[0]["status"] == "UNRESOLVED"
    assert len(scope["REQUEST_LEDGER"]) == 1
    assert scope["_BATCH_DEADLINE"] is None
    output = capsys.readouterr().out
    assert "Polling timed out" in output and "no new jobs" in output
    assert rows[0]["request_id"] in output
    assert "1/2 results collected" in output


def test_batch_http_deadline_clamps_timeout_before_socket(example, monkeypatch):
    scope, _, target, _ = example
    clock = SimpleNamespace(now=1)
    scope["time"] = SimpleNamespace(perf_counter=lambda: clock.now)
    scope["_BATCH_DEADLINE"] = 4
    calls = []
    def open_response(req, *, timeout):
        calls.append(timeout)
        body = BytesIO(b'{"status":"ok"}')
        body.status = 200
        return body
    monkeypatch.setattr(scope["_OPENER"], "open", open_response)
    assert scope["_request_json"](target, "GET", "/health") == (200, {"status": "ok"})
    assert calls == [3]
    clock.now = 4
    with pytest.raises(TimeoutError, match="Batch wait limit"):
        scope["_request_json"](target, "GET", "/health")
    assert calls == [3]


def test_preflight_logs_before_network_and_never_exposes_credentials(example, monkeypatch, capsys):
    scope, _, target, _ = example
    monkeypatch.setenv(target["token_env"], "private-fixture-token")
    seen = []
    def http(target, method, path, **kwargs):
        log = capsys.readouterr().out
        seen.append(log)
        assert method == "GET"
        if path == "/health":
            assert "Checking gateway health" in log
            return 200, {"status": "ok", "mode": "modal"}
        assert "Checking model 1/1" in log
        return 200, {"model_id": target["model_id"], "quantization": target["reference_quantization"],
                     "revision": target["reference_weight_revision"], "runtime": target["reference_backend"]}
    scope["_request_json"] = http
    scope["_preflight"]([target])
    log = "".join(seen) + capsys.readouterr().out
    assert "Connection and model checks: 1/1 PASS" in log
    assert target["base_url"] not in log and "private-fixture-token" not in log


@pytest.mark.parametrize("comparison", ["single_turn", "multi_turn", "both"])
def test_sequential_keeps_each_model_contiguous(notebook_scope, comparison):
    scope = notebook_scope
    scope.update(COMPARISON_TYPE=comparison, BATCH_EXECUTION="sequential")
    scope["_preflight"] = lambda targets: targets
    targets = scope["TARGETS"][:2]
    single = scope["CASES"][:2]
    dialogue = [{"id": f"turn-{i:02}", "turn": i, "prompt": f"Prompt {i}"} for i in (1, 2)]
    cases = single if comparison == "single_turn" else dialogue if comparison == "multi_turn" else single + dialogue
    calls = []
    def generate(case, target, *, retry_cutoff):
        calls.append((target["model_id"], case["id"]))
        if "turn" in case:
            assert len(case["messages"]) == 2 * case["turn"] - 1
            assert all(m["content"] == target["model_id"] for m in case["messages"][1::2])
        return {"case": case["id"], "model": target["model_id"], "turn": case.get("turn"),
                "status": "completed", "request_id": "fixture", "error": "",
                "answer_assessment": "natural_stop", "runtime_identity_check": "matched",
                "answer": target["model_id"]}
    scope["_run_generation"] = generate
    rows = scope["_run_batch"](cases, targets)
    assert calls == [(t["model_id"], c["id"]) for t in targets for c in cases]
    assert len(rows) == len(calls)


def test_short_remaining_budget_never_creates_request_or_posts(example, capsys):
    scope, case, target, _ = example
    scope.update(MAX_BATCH_WAIT_SECONDS=30, MAX_WAIT_SECONDS=1200,
                 HTTP_TIMEOUT_SECONDS=25, POLL_INTERVAL_SECONDS=6)
    scope["_preflight"] = lambda targets: targets
    scope["_request_json"] = lambda *a, **k: pytest.fail("Unexpected network")
    with pytest.raises(TimeoutError, match="Insufficient batch wait"):
        scope["_run_batch"]([case], [target])
    assert not scope["REQUEST_LEDGER"]
    assert "No new POST" in capsys.readouterr().out
    assert scope["_BATCH_DEADLINE"] is None


def test_stopped_batch_exports_only_partial_csv(example, tmp_path):
    scope, case, target, response = example
    scope["results"] = [scope["_extract_record"](case, target, "fixture", response("fixture"), 1, "")]
    scope["RESULT_CONFIG_SNAPSHOT"] = scope["_result_config_snapshot"]()
    scope.update(BATCH_STATE="stopped", EXPORT_METRICS_CSV=True,
                 METRICS_CSV_PATH=str(tmp_path / "benchmark.csv"))
    exec(_notebook_code("gpu4-14"), scope)
    assert not (tmp_path / "benchmark.csv").exists()
    assert (tmp_path / "benchmark.partial.csv").is_file()
    original = (tmp_path / "benchmark.partial.csv").read_bytes()
    exec(_notebook_code("gpu4-14"), scope)
    assert (tmp_path / "benchmark.partial.1.csv").read_bytes() == original
    assert (tmp_path / "benchmark.partial.csv").read_bytes() == original


def test_resumed_mixed_acquisition_preserves_original_metrics_and_no_duplicate_posts(example, tmp_path, capsys):
    scope, case, target, response = example
    scope["_preflight"] = lambda targets: targets
    cases = scope["CASES"][:3]
    # Seed one completed result, one admitted request with no local result,
    # and a third unsubmitted case. All three must be collected on resume.
    posts = []
    gets = []
    def http(target, method, path, payload=None, **kwargs):
        if method == "POST":
            posts.append(payload["request_id"])
            return 202, response(payload["request_id"])
        request_id = path.rsplit("/", 1)[-1]
        gets.append(request_id)
        return 200, response(request_id)
    scope["_request_json"] = http
    old = dict(scope["_run_generation"](cases[0], target))
    old_id = old["request_id"]
    pending_id = str(scope["uuid"].uuid4())
    scope["REQUEST_LEDGER"][scope["_job_key"](cases[1], target)] = {
        "request_id": pending_id, "idempotency_key": str(scope["uuid"].uuid4()),
    }
    rows = scope["_run_batch"](cases, [target])
    assert [r["result_source"] for r in rows] == ["cached_ledger", "recovered_get", "new_submission"]
    assert scope["_batch_result_kind"](rows, "completed") == "resumed"
    assert len(posts) == 2 and posts[0] == old_id and gets == [pending_id]
    assert {k:v for k,v in rows[0].items() if k != "result_source"} == old
    assert rows[1]["client_e2e_s"] is None
    assert "result_source" not in scope["REQUEST_LEDGER"][scope["_job_key"](cases[0], target)]["record"]
    scope.update(results=rows, BATCH_STATE="completed", EXPORT_METRICS_CSV=True,
                 METRICS_CSV_PATH=str(tmp_path / "metrics.csv"))
    scope["RESULT_CONFIG_SNAPSHOT"] = scope["_result_config_snapshot"]()
    exec(_notebook_code("gpu4-14"), scope)
    original = (tmp_path / "metrics.resumed.csv").read_bytes()
    exec(_notebook_code("gpu4-14"), scope)
    assert original == (tmp_path / "metrics.resumed.1.csv").read_bytes()
    assert original == (tmp_path / "metrics.resumed.csv").read_bytes()
    assert not (tmp_path / "metrics.csv").exists()
    rows = list(csv.DictReader(original.decode().splitlines()))
    assert [r["result_source"] for r in rows] == ["cached_ledger", "recovered_get", "new_submission"]
    assert {r["batch_result_type"] for r in rows} == {"resumed"}
    assert rows[1]["client_e2e_s"] == ""
    assert old_id not in original.decode() and pending_id not in original.decode()
    output = capsys.readouterr().out
    assert "Cached ledger result" in output and "Recovered result (GET)" in output and "New submission" in output
    assert "not a fresh benchmark" in output


def test_unknown_acquisition_cannot_be_labeled_fresh(example):
    scope, _, _, _ = example
    assert scope["_batch_result_kind"]([{"status": "completed"}], "completed") == "unverified"
    assert scope["_batch_result_kind"]([{"result_source": "new_submission"}], "stopped") == "partial"


def test_fresh_batch_flags_unverified_runtime_in_display_and_export(example, tmp_path, capsys):
    scope = _complete_fixture_batch(example)
    scope.update(EXPORT_METRICS_CSV=True, METRICS_CSV_PATH=str(tmp_path / "metrics.csv"))
    exec(_notebook_code("gpu4-12"), scope)
    assert "Batch result type: fresh | Runtime identity: unverified" in capsys.readouterr().out
    exec(_notebook_code("gpu4-14"), scope)
    assert not (tmp_path / "metrics.csv").exists()
    with (tmp_path / "metrics.runtime-unverified.csv").open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert row["batch_result_type"] == "fresh"
    assert row["batch_runtime_identity_check"] == row["runtime_identity_check"] == "unverified"


@pytest.mark.parametrize("language", ["en", "vi"])
def test_health_cold_start_retries_only_get_and_preserves_shared_check(
    example, monkeypatch, capsys, language
):
    scope, _, target, _ = example
    scope["DISPLAY_LANGUAGE"] = language
    monkeypatch.setenv(target["token_env"], "private-fixture-token")
    waits, calls = [], []
    scope["time"] = SimpleNamespace(perf_counter=lambda: sum(waits), sleep=waits.append)
    targets = [{**item, "base_url": target["base_url"]} for item in scope["TARGETS"]]
    replies = iter([TimeoutError("private-fixture-token"), (503, {}),
                    (200, {"status": "ok", "mode": "modal"})])

    def http(current, method, path, **kwargs):
        assert method == "GET"
        calls.append((path, kwargs.get("timeout")))
        if path == "/health":
            assert "_token" not in current
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return reply
        return 200, {"model_id": current["model_id"],
                     "quantization": current["reference_quantization"],
                     "revision": current["reference_weight_revision"],
                     "runtime": current["reference_backend"]}

    scope["_request_json"] = http
    assert len(scope["_preflight"](targets)) == 4
    assert calls[:3] == [("/health", 120)] * 3
    assert len(calls) == 7 and waits == [5, 5]
    log = capsys.readouterr().out
    assert "HTTP 503" in log and "3/3" in log
    assert target["base_url"] not in log and "private-fixture-token" not in log
    assert scope["REQUEST_LEDGER"] == {}
    assert scope["HTTP_TIMEOUT_SECONDS"] == 25


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_health_nontransient_http_failure_stops_immediately(example, status, capsys):
    scope, _, target, _ = example
    calls = []
    scope["time"] = SimpleNamespace(perf_counter=lambda: 0,
                                     sleep=lambda _: pytest.fail("Unexpected retry"))
    def http(current, method, path, **kwargs):
        calls.append((method, path))
        return status, {"private": target["_token"]}
    scope["_request_json"] = http
    with pytest.raises(RuntimeError, match=f"GET /health.*HTTP {status}.*attempts=1") as caught:
        scope["_check_gateway_health"](target)
    assert calls == [("GET", "/health")]
    assert target["_token"] not in str(caught.value) + capsys.readouterr().out
    assert not scope["REQUEST_LEDGER"]


@pytest.mark.parametrize("problem", ["tls", "invalid", "mode", "status", "protocol"])
def test_health_invalid_or_mismatched_response_not_retried(example, problem):
    scope, _, target, _ = example
    scope["time"] = SimpleNamespace(perf_counter=lambda: 0,
                                     sleep=lambda _: pytest.fail("Unexpected retry"))
    calls = []
    def http(current, method, path, **kwargs):
        calls.append((method, path))
        if problem == "tls":
            raise scope["error"].URLError(scope["ssl"].SSLError("private error"))
        if problem == "invalid":
            raise ValueError("private error")
        if problem == "protocol":
            raise scope["HTTPException"]("private error")
        return 200, {"status": "unhealthy" if problem == "status" else "ok",
                     "mode": "mock" if problem == "mode" else "modal"}
    scope["_request_json"] = http
    with pytest.raises(RuntimeError, match="GET /health") as caught:
        scope["_check_gateway_health"](target)
    assert "private error" not in str(caught.value)
    assert calls == [("GET", "/health")]


@pytest.mark.parametrize("status", [502, 503, 504])
def test_health_retries_are_bounded(example, status):
    scope, _, target, _ = example
    waits, calls = [], []
    scope["time"] = SimpleNamespace(perf_counter=lambda: sum(waits), sleep=waits.append)
    def http(current, method, path, **kwargs):
        calls.append((method, path, kwargs["timeout"]))
        return status, {}
    scope["_request_json"] = http
    with pytest.raises(RuntimeError, match=f"HTTP {status}.*attempts=3.*elapsed=10.0s"):
        scope["_check_gateway_health"](target)
    assert calls == [("GET", "/health", 120)] * 3 and waits == [5, 5]


def test_health_connection_error_and_batch_deadline(example):
    scope, _, target, _ = example
    clock = SimpleNamespace(now=0)
    waits, calls = [], []
    def sleep(seconds):
        waits.append(seconds)
        clock.now += seconds
    scope["time"] = SimpleNamespace(perf_counter=lambda: clock.now, sleep=sleep)
    scope["_BATCH_DEADLINE"] = 8
    def http(current, method, path, **kwargs):
        calls.append((method, path, kwargs["timeout"]))
        clock.now += 1
        raise scope["error"].URLError(OSError("private URL"))
    scope["_request_json"] = http
    with pytest.raises(RuntimeError, match="connection error.*attempts=2") as caught:
        scope["_check_gateway_health"](target)
    assert calls == [("GET", "/health", 8), ("GET", "/health", 2)]
    assert waits == [5] and "private URL" not in str(caught.value)
    assert not scope["REQUEST_LEDGER"]


def test_health_batch_wait_limit_is_not_swallowed(example):
    scope, _, target, _ = example
    scope["_request_json"] = lambda *a, **kw: (_ for _ in ()).throw(
        scope["_BatchWaitLimit"]("Batch wait limit reached.")
    )
    with pytest.raises(scope["_BatchWaitLimit"]):
        scope["_check_gateway_health"](target)


@pytest.mark.parametrize(("method", "path", "authenticated"), [
    ("GET", "/health", False),
    ("GET", "/v1/models/qwen3p8_flash_next", True),
    ("GET", "/v1/jobs/by-request/example", True),
    ("POST", "/v1/jobs/generations", True),
])
def test_application_user_agent_preserves_request_contract(example, method, path, authenticated):
    scope, _, target, _ = example
    current = {**target}
    if not authenticated:
        current.pop("_token")
    payload = {"model": target["model_id"]} if method == "POST" else None
    calls = []

    def open_response(req, *, timeout):
        calls.append(req)
        assert req.get_method() == method
        assert req.get_header("User-agent") == "Multi-Model-LLM-Text-AI-Inference/1.0.0"
        assert req.get_header("Accept") == "application/json"
        assert req.get_header("Authorization") == (
            "Bearer " + target["_token"] if authenticated else None
        )
        assert req.get_header("Idempotency-key") == ("fixture-key" if payload else None)
        assert req.data == (json.dumps(payload).encode("utf-8") if payload else None)
        body = BytesIO(b'{"status":"ok"}')
        body.status = 200
        return body

    scope["_OPENER"] = SimpleNamespace(open=open_response)
    assert scope["_request_json"](current, method, path, payload, key="fixture-key") == (
        200, {"status": "ok"}
    )
    assert len(calls) == 1


def test_alternate_expected_hardware_and_stale_selection(notebook_scope):
    scope = notebook_scope
    scope["EXPECTED_GPU_BY_MODEL"] = {"qwen3p8_flash_next": "H100 80GB HBM3"}
    assert not scope["_selection_is_current"]()
    nb = json.loads(NOTEBOOK.read_text())
    cell = next(c for c in nb["cells"] if c["cell_type"] == "code"
                and "TARGETS = [" in "".join(c["source"]))
    exec(compile("".join(cell["source"]), cell["id"], "exec"), scope)
    assert scope["selected_targets"][0]["deployment_hardware"] == "H100 80GB HBM3"
    assert scope["_selection_is_current"]()
    scope["EXPECTED_GPU_BY_MODEL"]["qwen3p8_flash_next"] = "A100"
    assert not scope["_selection_is_current"]()


def test_portable_output_preserves_answers(example, monkeypatch):
    scope, case, target, response = example
    row = scope["_extract_record"](case, target, "fixture", response("fixture"), 5, "")
    rows = [{**row, "turn": None, "answer": "Independent fixture answer"},
            {**row, "turn": 1, "answer": "Dialogue fixture answer"}]
    monkeypatch.setitem(scope, "_result_summary_png", lambda *args, **kwargs: None)
    reports = scope["_result_reports"](rows, "both", 1, 1, 1)
    for row in rows:
        for mime in ("text/html", "text/plain"):
            assert any(row["answer"] in report.get(mime, "") for report in reports)


@pytest.mark.parametrize("count", [1, 4])
@pytest.mark.parametrize("language", ["en", "vi"])
def test_renderer_variable_models_and_missing_metrics(example, count, language):
    scope, case, target, response = example
    scope["DISPLAY_LANGUAGE"] = language
    row = scope["_extract_record"](case, target, "fixture", response("fixture"), 5, "")
    rows = [{**row, "model": f"custom-model-{i}", "answer": "<script>é Việt</script>\n" + "x" * 3000,
             "worker_elapsed_seconds": None, "output_tokens": i,
             "client_e2e_s": 5 if i == 0 else None} for i in range(count)]
    report = scope["_results_html"](rows)
    assert "custom-model-0" in report and "5.00 (n=1)" in report
    missing = "Unavailable" if language == "en" else "Không có dữ liệu"
    assert f"{missing} (n=0)" in report
    assert "&lt;script&gt;é Việt&lt;/script&gt;" in report and "<script>" not in report
    bundles = scope["_result_reports"](rows, "single_turn", 1, 0, count)
    assert all(any(r["answer"] in b.get("text/plain", "") for b in bundles) for r in rows)
    assert f"{missing} (n=0)" in bundles[0]["text/plain"]


def test_renderer_partial_failed_and_empty_reports(example):
    scope, case, target, response = example
    row = scope["_extract_record"](case, target, "fixture", response("fixture"), 1, "")
    failed = {**row, "status": "failed", "answer": None, "client_e2e_s": 99.0,
              "answer_assessment": "unavailable", "error": "<failure>"}
    report = scope["_results_html"]([row, failed])
    assert "1/2" in report
    assert "1.00 (n=1)" in report and "99.00" in report
    assert "&lt;failure&gt;" in report
    assert "0/0" in scope["_results_html"]([])
    reports = scope["_result_reports"]([row], "both", 1, 3, 1)
    assert len(reports) == 4 and "1/1" in reports[0]["text/html"]


@pytest.mark.parametrize("mode", ["single_turn", "multi_turn", "both"])
def test_optional_png_failure_preserves_results(example, monkeypatch, mode):
    scope, case, target, response = example
    row = scope["_extract_record"](case, target, "fixture", response("fixture"), 5, "")
    rows = [{**row, "turn": None, "answer": "Independent fixture answer"},
            {**row, "turn": 1, "answer": "Dialogue fixture answer"}]
    if mode != "both":
        rows = [rows[mode == "multi_turn"]]

    def fail(*args, **kwargs):
        raise RuntimeError("fixture rendering failure")

    monkeypatch.setitem(scope, "_result_summary_png", lambda *args, **kwargs: None)
    expected = scope["_result_reports"](rows, mode, 1, 1, 1)
    monkeypatch.setitem(scope, "_result_summary_png", fail)
    assert scope["_result_reports"](rows, mode, 1, 1, 1) == expected
    for row in rows:
        assert any(row["answer"] in report["text/plain"] for report in expected)
        assert any(row["answer"] in report["text/html"] for report in expected)


def test_optional_png_missing_import(example, monkeypatch):
    import builtins

    scope, case, target, response = example
    row = scope["_extract_record"](case, target, "fixture", response("fixture"), 5, "")
    original_import = builtins.__import__

    def no_matplotlib(name, *args, **kwargs):
        if name.startswith("matplotlib"):
            raise ImportError("fixture unavailable")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_matplotlib)
    reports = scope["_result_reports"]([row], "single_turn", 1, 0, 1)
    assert all(set(report) == {"text/html", "text/plain"} for report in reports)
    assert row["answer"] in reports[1]["text/plain"]


def test_optional_png_real_render_and_save_failure(example, monkeypatch):
    import base64

    figure = pytest.importorskip("matplotlib.figure")
    image = pytest.importorskip("PIL.Image")
    scope, case, target, response = example
    row = scope["_extract_record"](case, target, "fixture", response("fixture"), 5, "")
    rows = [{**row, "turn": None, "answer": "Independent fixture answer"},
            {**row, "turn": 1, "answer": "Dialogue fixture answer", "worker_elapsed_seconds": None}]
    reports = scope["_result_reports"](rows, "both", 1, 1, 1)
    for index in (0, 1, 3):
        raw = base64.b64decode(reports[index]["image/png"], validate=True)
        assert raw.startswith(b"\x89PNG\r\n\x1a\n")
        with image.open(BytesIO(raw)) as png:
            png.load()
            assert png.format == "PNG"
            assert png.width > 0 and png.height > 0

    def fail(*args, **kwargs):
        raise RuntimeError("fixture save failure")

    monkeypatch.setattr(figure.Figure, "savefig", fail)
    assert scope["_result_reports"](rows, "both", 1, 1, 1) == [
        {key: value for key, value in report.items() if key != "image/png"}
        for report in reports
    ]

@pytest.mark.parametrize("language", ["en", "vi"])
def test_compact_polling_preserves_all_gets_and_heartbeat(example, capsys, language):
    scope, case, target, response = example
    scope["DISPLAY_LANGUAGE"] = language
    assert scope["VERBOSE_POLLING"] is False
    delays, calls = [], []
    scope["time"] = SimpleNamespace(perf_counter=lambda: sum(delays), sleep=delays.append)
    scope["POLL_INTERVAL_SECONDS"] = 6
    scope["MAX_WAIT_SECONDS"] = 100
    def http(target, method, path, payload=None, **kwargs):
        calls.append(method)
        if method == "POST":
            return 202, {**response(payload["request_id"]), "status": "queued"}
        job = response(path.rsplit("/", 1)[-1])
        if calls.count("GET") < 10:
            job["status"] = "running"
        return 200, job
    scope["_request_json"] = http
    capsys.readouterr()
    row = scope["_run_generation"](case, target)
    log = capsys.readouterr().out
    prefix = "Polling " if language == "en" else "Đang polling "
    assert row["status"] == "completed"
    assert calls == ["POST"] + ["GET"] * 10 and delays == [6] * 9
    assert log.count(prefix) == 3
    assert "queued" in log and "running" in log and "completed" in log
    assert row["request_id"] in log
    assert target["base_url"] not in log and target["_token"] not in log


@pytest.mark.parametrize("language", ["en", "vi"])
def test_native_dashboard_measured_coverage_and_missing_semantics(example, language):
    scope, case, target, response = example
    scope["DISPLAY_LANGUAGE"] = language
    row = scope["_extract_record"](case, target, "fixture", response("fixture"), 5, "")
    common = {**row, "status": "completed", "runtime_identity_check": "matched",
              "turn": None, "server_total_ms": 10, "queue_ms": 0, "prefill_ms": 2,
              "decode_ms": 8, "reading_tokens_per_s": 11, "decode_tokens_per_s": 12,
              "client_e2e_s": 5, "observed_gpu_memory_mib": 30, "worker_elapsed_seconds": 2,
              "runtime_startup_seconds": 0, "inference_http_seconds": 2, "runtime_reused": False,
              "runtime_load_id": "fixture", "prefill_tokens": 2}
    strata = {**common, "model": "qwen3p8_flash_next", "runtime_backend": "strata",
              "decode_steps": None, "engine_ttft_ms": None, "engine_tpot_ms": None}
    llama = {**common, "model": "nanbeige4_3_33b", "runtime_backend": "llama.cpp",
             "decode_steps": 2, "engine_ttft_ms": 2, "engine_tpot_ms": 4}
    failed = {**llama, "status": "failed", "decode_tokens_per_s": 999}
    rows = [strata, llama, failed]
    before = [dict(r) for r in rows]
    assert scope["_telemetry_coverage"](rows) == ((14, 14), (31, 31))
    assert scope["_telemetry_coverage"]([]) == ((0, 0), (0, 0))
    assert scope["_missing_label"]({**strata, "runtime_identity_check": "unverified"}, "engine_tpot_ms") == (
        "Unavailable" if language == "en" else "Không có dữ liệu")
    reports = scope["_result_reports"](rows, "single_turn", 1, 0, 2)
    dashboard, details = reports
    labels = ("Unsupported", "Not measured", "Not applicable") if language == "en" else (
        "Không hỗ trợ", "Chưa đo", "Không áp dụng")
    for key in ("text/html", "text/plain"):
        assert labels[0] in dashboard[key] and labels[1] not in dashboard[key]
        assert labels[2] in details[key]
        assert "14/14" in dashboard[key] and "31/31" in dashboard[key]
        assert "12.00 (n=1)" in dashboard[key]
        assert "999.00" not in dashboard[key]
    assert "0.00 (n=1)" in dashboard["text/plain"]
    assert scope["_field_text"](llama, "runtime_reused") == "False"
    assert scope["_telemetry_coverage"]([strata]) == ((6, 6), (14, 14))
    assert scope["_telemetry_coverage"]([{**strata, "runtime_identity_check": "unverified"}]) == (
        (6, 8), (14, 17))
    assert scope["_telemetry_coverage"]([{**llama, "engine_tpot_ms": None}]) == (
        (7, 8), (16, 17))
    labels_by_key = dict(scope["_result_fields"]())
    for key in ("decode_steps", "engine_ttft_ms", "engine_tpot_ms"):
        assert labels_by_key[key] not in scope["_result_details_text"]([strata])
        assert labels_by_key[key] in scope["_result_details_text"]([llama])
    assert rows == before
