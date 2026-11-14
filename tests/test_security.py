"""Security regressions remain CPU-only and require no cloud credentials."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.auth_guard import AccessGuard
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.security_monitor import SecurityMonitor, route_label
from conftest import OWNER, CLIENT_A, auth


def test_pre_auth_ceiling_applies_to_valid_tokens_and_public_requests():
    settings = Settings(owner_token=OWNER, max_requests_per_minute_per_peer=10)
    with TestClient(create_api(settings)) as client:
        for _ in range(10):
            assert client.get("/health").status_code == 200
        rejected = client.get("/v1/ops/metrics", headers=auth())
        assert rejected.status_code == 429
        assert rejected.json()["detail"] == "Request rate limit reached before authentication"
        assert rejected.headers["retry-after"] == "60"
        assert rejected.headers["cache-control"] == "no-store"
        assert rejected.headers["x-content-type-options"] == "nosniff"


def test_catalog_public_but_detail_private_and_metrics_owner_only(client):
    assert client.get("/v1/models").status_code == 200
    assert client.get("/v1/models/ornith_1_5_35b_a3b").status_code == 401
    assert client.get("/v1/ops/metrics", headers=auth(CLIENT_A)).status_code == 404


def test_monitor_is_bounded_to_known_categories_not_raw_path_or_payload(client, caplog):
    secret = "NEVER_LOG_PROMPT_PRIVATE_LEDGER_102938"
    with caplog.at_level(logging.INFO, logger="multi_model_llm_text_ai_inference.access"):
        assert client.get(f"/v1/jobs/{secret}", headers=auth()).status_code == 422
    metrics = client.get("/v1/ops/metrics", headers=auth()).json()
    assert metrics["scope"] == "all_clients"
    assert metrics["http_metrics_scope"] == "gateway_process_only"
    assert metrics["route_counts"]["job_status"] >= 1
    assert metrics["pre_route_rejection_reasons"]["validation"] >= 1
    assert secret not in json.dumps(metrics)
    assert secret not in caplog.text
    assert route_label("/v1/jobs/bad-guess") == "job_status"
    assert route_label("/v1/malicious/path/can/be/anything") == "other"


def test_audit_records_only_fixed_fields(caplog):
    settings = Settings(owner_token=OWNER, access_audit_enabled=True,
                        max_audit_events_per_minute=2)
    with TestClient(create_api(settings)) as client, caplog.at_level(
        logging.INFO, logger="multi_model_llm_text_ai_inference.access"
    ):
        client.get("/v1/models/PRIVATE_BANK_ACCOUNT_REFERENCE", headers=auth())
        client.get("/v1/models/PRIVATE_BANK_ACCOUNT_REFERENCE", headers=auth())
        client.get("/v1/models/PRIVATE_BANK_ACCOUNT_REFERENCE", headers=auth())
        snapshot = client.get("/v1/ops/metrics", headers=auth()).json()
    assert caplog.text.count('"event": "gateway_access"') == 2
    assert snapshot["audit_events_dropped"] >= 1
    assert "PRIVATE_BANK_ACCOUNT_REFERENCE" not in caplog.text
    assert OWNER not in caplog.text
    assert "PRIVATE_BANK_ACCOUNT_REFERENCE" not in json.dumps(snapshot)


def test_guard_thread_safety_and_process_wide_ceiling():
    settings = Settings(owner_token=OWNER, max_requests_per_minute_per_peer=40,
                        max_requests_per_minute_per_process=70)
    guard = AccessGuard(settings)
    with ThreadPoolExecutor(max_workers=16) as pool:
        accepted = list(pool.map(lambda i: guard.allow_pre_auth(f"peer-{i % 3}") is None,
                                 range(150)))
    assert sum(accepted) == 70
    assert len(guard.process_requests) == 70
    assert guard.allow_pre_auth("brand-new-peer") == 60


def test_lockout_is_not_cleared_by_valid_token_on_locked_peer():
    guard = AccessGuard(Settings(owner_token=OWNER))
    peer = "192.0.2.25"
    bad = "Bearer not-an-authorized-token-1234567890"
    assert guard.authenticate(peer, bad) == (None, None)
    assert guard.authenticate(peer, bad) == (None, None)
    assert guard.authenticate(peer, bad) == (None, 900)
    assert guard.authenticate(peer, f"Bearer {OWNER}") == (None, 900)


def test_monitor_no_unbounded_labels_and_no_prompts():
    monitor = SecurityMonitor(audit_enabled=False)
    monitor.record(path="/unexpected/" + "x" * 1200, method="NONSTANDARD",
                   status_code=418, duration_ms=9e12, rejection="attacker-requested")
    snapshot = monitor.snapshot()
    assert snapshot["route_counts"]["other"] == 1
    assert snapshot["http_status_counts"]["other"] == 1
    assert snapshot["http_latency_ms_max"] == 3600000
    assert "attacker" not in json.dumps(snapshot)


def test_authentication_header_no_forwarded_header_spoofing(client):
    # X-Forwarded-For cannot become the lockout identity in the gateway.
    header = {"X-Forwarded-For": "203.0.113.54", "Authorization": "Bearer invalid-token-0000000000000"}
    for expected in (401, 401, 429):
        assert client.get("/v1/ops/metrics", headers=header).status_code == expected
    header["X-Forwarded-For"] = "198.51.100.1"
    assert client.get("/v1/ops/metrics", headers=header).status_code == 429


def test_configuration_rejects_overlapping_owner_or_client_digest():
    import hashlib
    import pytest
    owner_digest = hashlib.sha256(OWNER.encode()).hexdigest()
    with pytest.raises(ValueError, match="exactly one"):
        Settings(owner_token=OWNER, client_key_hashes={"client_a": (owner_digest,)})
    same = hashlib.sha256(CLIENT_A.encode()).hexdigest()
    with pytest.raises(ValueError, match="exactly one"):
        Settings(owner_token=OWNER, client_key_hashes={"client_a": (same,), "client_b": (same,)})


def test_guard_retains_lockout_when_peer_table_is_full():
    guard = AccessGuard(Settings(owner_token=OWNER))
    guard.maximum_peers = 1
    bad = "Bearer invalid-private-example-0000000"
    for _ in range(3):
        guard.authenticate("192.0.2.10", bad)
    assert guard.authenticate("192.0.2.11", f"Bearer {OWNER}")[0] is None
    assert list(guard.peers) == ["192.0.2.10"]
    assert guard.authenticate("192.0.2.10", f"Bearer {OWNER}")[0] is None


def test_invalid_audit_env_flag_fails_closed(monkeypatch):
    import pytest
    monkeypatch.setenv("LLM_TEXT_OWNER_TOKEN", OWNER)
    monkeypatch.setenv("LLM_TEXT_ACCESS_AUDIT_ENABLED", "enable-ish")
    with pytest.raises(ValueError, match="must be 0 or 1"):
        Settings.from_environment()


def test_concurrent_identical_requests_only_create_one_job(client):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4

    body = {"request_id": str(uuid4()), "model": "finance_assistant",
            "purpose": "general_chat", "messages": [{"role": "user", "content": "Hello CPU only"}]}
    headers = {**auth(), "Idempotency-Key": "concurrent-example-00001"}

    def submit(_):
        response = client.post("/v1/jobs/generations", json=body, headers=headers)
        return response.status_code, response.json().get("job_id")

    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(submit, range(12)))
    assert [x[0] for x in responses].count(202) == 1
    assert all(status in (200, 202) for status, _ in responses)
    assert len({job_id for _, job_id in responses}) == 1


def test_concurrent_new_submissions_respect_quota(client):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4

    def submit(_):
        return client.post("/v1/jobs/generations", json={
            "request_id": str(uuid4()), "model": "finance_assistant",
            "purpose": "general_chat", "messages": [{"role": "user", "content": "Hello"}],
        }, headers=auth(CLIENT_A)).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(submit, range(15)))
    assert results.count(202) == 10
    assert results.count(429) == 5
