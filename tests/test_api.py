from __future__ import annotations

from uuid import uuid4

from conftest import CLIENT_A, CLIENT_B, OWNER, auth


def payload() -> dict:
    return {
        "request_id": str(uuid4()), "model": "finance_assistant",
        "purpose": "query_planning", "messages": [
            {"role": "system", "content": "Produce schema JSON only."},
            {"role": "user", "content": "Lọc giao dịch đã xác nhận trong tháng 10."},
        ],
        "context": {"today": "2026-11-15", "timezone": "Asia/Ho_Chi_Minh", "locale": "vi"},
        "response_format": {"type": "json_schema", "schema_id": "finance_query_plan_v1"},
        "model_config": {"temperature": 0, "max_output_tokens": 800},
    }


def test_public_routes_do_not_start_gpu(client):
    assert client.get("/").status_code == 200
    assert "Tiếng Việt" in client.get("/").text
    assert "Suy luận với nhiều mô hình ngôn ngữ." in client.get("/?lang=vi").text
    assert client.get("/docs/api").status_code == 200
    assert client.get("/health").json() == {
        "status": "ok", "version": "1.0.0", "component": "cpu_gateway",
        "mode": "mock", "gpu_checked": False,
    }
    catalog = client.get("/v1/models").json()
    assert len(catalog["models"]) == 3
    assert all(m["gpu_ready"] is False and m["status"] == "configured"
               for m in catalog["models"])
    assert "muse_glimmer_30b" not in [m["model_id"] for m in catalog["models"]]


def test_protected_model_detail_and_opts(client):
    assert client.get("/v1/models/finance_assistant").status_code == 401
    r = client.get("/v1/models/finance_assistant", headers=auth())
    assert r.status_code == 200
    assert r.json()["model_id"] == "ornith_1_5_35b_a3b"
    assert r.json()["native_json_schema_verified"] is False
    assert "reasoning_effort" not in r.json()["model_config_schema"]["properties"]


def test_generation_and_recovery(client):
    data = payload()
    headers = {**auth(), "Idempotency-Key": "sample-key-0001"}
    created = client.post("/v1/jobs/generations", headers=headers, json=data)
    assert created.status_code == 202
    result = created.json()
    assert result["status"] == "completed" and result["mock"] is True
    assert result["result"]["type"] == "mock"
    assert result["metrics"]["input_tokens"] is None
    assert result["metrics"]["peak_gpu_memory_mib"] is None
    assert "Lọc giao dịch" not in str(result)
    assert created.headers["location"] == f'/v1/jobs/{result["job_id"]}'
    assert client.get(created.headers["location"], headers=auth()).json()["job_id"] == result["job_id"]
    recovered = client.get(f'/v1/jobs/by-request/{data["request_id"]}', headers=auth())
    assert recovered.status_code == 200 and recovered.json()["job_id"] == result["job_id"]
    replay = client.post("/v1/jobs/generations", headers=headers, json=data)
    assert replay.status_code == 200 and replay.json()["job_id"] == result["job_id"]


def test_idempotency_conflict_does_not_reexecute(client):
    data = payload()
    headers = {**auth(), "Idempotency-Key": "sample-key-0002"}
    assert client.post("/v1/jobs/generations", headers=headers, json=data).status_code == 202
    data["messages"][1]["content"] = "Something different"
    assert client.post("/v1/jobs/generations", headers=headers, json=data).status_code == 409


def test_other_client_cannot_see_jobs(client):
    data = payload()
    created = client.post("/v1/jobs/generations", headers=auth(CLIENT_A), json=data)
    assert created.status_code == 202
    url = created.headers["location"]
    assert client.get(url, headers=auth(CLIENT_B)).status_code == 404
    assert client.get(f'/v1/jobs/by-request/{data["request_id"]}', headers=auth(CLIENT_B)).status_code == 404
    assert client.get(url, headers=auth(OWNER)).status_code == 404  # strict owner scope
    assert client.get(url, headers=auth(CLIENT_A)).status_code == 200


def test_same_request_id_isolated_by_client(client):
    data = payload()
    a = client.post("/v1/jobs/generations", headers=auth(CLIENT_A), json=data)
    b = client.post("/v1/jobs/generations", headers=auth(CLIENT_B), json=data)
    assert a.status_code == b.status_code == 202
    assert a.json()["job_id"] != b.json()["job_id"]


def test_benchmark_is_opt_in_and_limited(client):
    data = payload()
    data.pop("model")
    data["models"] = ["ornith_1_5_35b_a3b", "nanbeige4_3_33b"]
    data["purpose"] = "comparison"
    data["max_gpu_seconds"] = 120
    assert client.post("/v1/jobs/benchmarks", headers=auth(), json=data).status_code == 422
    data["opt_in"] = True
    created = client.post("/v1/jobs/benchmarks", headers=auth(), json=data)
    assert created.status_code == 202
    assert len(created.json()["runs"]) == 2
    assert all(r["mock"] and r["status"] == "completed" for r in created.json()["runs"])


def test_unknown_model_and_unknown_options_rejected(client):
    data = payload()
    data["model"] = "unknown"
    assert client.post("/v1/jobs/generations", headers=auth(), json=data).status_code == 422
    data["model"] = "ornith_1_5_35b_a3b"
    data["model_config"]["reasoning_effort"] = "high"
    assert client.post("/v1/jobs/generations", headers=auth(), json=data).status_code == 422
    data["model_config"].pop("reasoning_effort")
    data["model"] = "muse_glimmer_30b"
    assert client.post("/v1/jobs/generations", headers=auth(), json=data).status_code == 422


def test_validation_error_never_includes_raw_private_prompt(client):
    data = payload()
    data["private_field"] = "BANK_PRIVATE_SECRET_123"
    response = client.post("/v1/jobs/generations", headers=auth(), json=data)
    assert response.status_code == 422
    assert "BANK_PRIVATE_SECRET_123" not in response.text


def test_request_rejected_before_body_on_unauthorized(client):
    private = b"PRIVATE_LEDGER_DATA" * 9000
    result = client.post("/v1/jobs/generations", content=private)
    assert result.status_code == 401
    assert b"PRIVATE_LEDGER_DATA" not in result.content


def test_large_request_and_model_option_limits(client):
    response = client.post("/v1/jobs/generations", headers=auth(), content=b"a" * 200_000)
    assert response.status_code == 413
    data = payload()
    data["model_config"]["max_output_tokens"] = 1_000_000
    assert client.post("/v1/jobs/generations", headers=auth(), json=data).status_code == 422


def test_lockout_and_client_metrics(client):
    headers = {"Authorization": "Bearer invalid-token-0000000000000"}
    assert client.get("/v1/ops/metrics", headers=headers).status_code == 401
    assert client.get("/v1/ops/metrics", headers=headers).status_code == 401
    final = client.get("/v1/ops/metrics", headers=headers)
    assert final.status_code == 429 and final.headers["Retry-After"] == "900"
    assert client.get("/v1/ops/metrics", headers=auth(OWNER)).status_code == 429
    # Other tests cover permissions on a fresh peer fixture, not a locked peer.


def test_metrics_owner_only(client):
    assert client.get("/v1/ops/metrics", headers=auth(CLIENT_A)).status_code == 404
    response = client.get("/v1/ops/metrics", headers=auth(OWNER))
    assert response.status_code == 200
    assert response.json()["job_counts_by_status"] == {}


def test_alias_change_does_not_retarget_accepted_job(client):
    from multi_model_llm_text_ai_inference.registry import ALIASES

    data = payload()
    first = client.post("/v1/jobs/generations", headers=auth(), json=data)
    assert first.status_code == 202
    original = ALIASES["finance_assistant"]
    try:
        ALIASES["finance_assistant"] = "nanbeige4_3_33b"
        replay = client.post("/v1/jobs/generations", headers=auth(), json=data)
        assert replay.status_code == 200
        assert replay.json()["job_id"] == first.json()["job_id"]
        assert replay.json()["model_used"] == first.json()["model_used"]
    finally:
        ALIASES["finance_assistant"] = original


def test_invalid_boolean_and_non_iso_date_rejected(client):
    data = payload()
    data["context"]["today"] = "15/11/2026"
    assert client.post("/v1/jobs/generations", headers=auth(), json=data).status_code == 422
    data["context"]["today"] = "2026-11-15"
    data["model_config"]["max_output_tokens"] = "800"
    assert client.post("/v1/jobs/generations", headers=auth(), json=data).status_code == 422


def test_rate_limit_after_ten_new_jobs(client):
    for _ in range(10):
        assert client.post("/v1/jobs/generations", headers=auth(CLIENT_A), json=payload()).status_code == 202
    rejected = client.post("/v1/jobs/generations", headers=auth(CLIENT_A), json=payload())
    assert rejected.status_code == 429
    assert rejected.headers["Retry-After"] == "60"
