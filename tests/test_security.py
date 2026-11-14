"""CPU-only regressions for authentication, overload, and proxy safety."""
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
        authenticated = client.get("/v1/ops/metrics", headers=auth())
        assert authenticated.status_code == 200
        rejected = client.get("/health")
        assert rejected.status_code == 429
        assert rejected.json()["detail"] == "Public request rate limit reached"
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
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", OWNER)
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
    assert results.count(202) == 15
    assert results.count(429) == 0


def test_trusted_proxy_rightmost_untrusted_hop_and_ipv6():
    from starlette.requests import Request

    guard = AccessGuard(Settings(owner_token=OWNER, trusted_proxy_cidrs=("10.8.0.0/24",)))

    def req(host, headers=()):
        return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"",
                        "headers": [(key.lower().encode(), value.encode()) for key, value in headers],
                        "client": (host, 1234)})

    assert guard.peer(req("198.51.100.2", [("X-Forwarded-For", "203.0.113.10")])) == "198.51.100.2"
    assert guard.peer(req("10.8.0.2", [("X-Forwarded-For", "203.0.113.10")])) == "203.0.113.10"
    # Spoofed leftmost XFF cannot override the rightmost untrusted IP.
    assert guard.peer(req("10.8.0.2", [
        ("X-Forwarded-For", "198.51.100.99, 203.0.113.10")
    ])) == "203.0.113.10"
    assert guard.peer(req("10.8.0.2", [
        ("X-Forwarded-For", "203.0.113.10, 10.8.0.3")
    ])) == "203.0.113.10"
    assert guard.peer(req("10.8.0.2", [("X-Forwarded-For", "not-an-ip")])) == "10.8.0.2"
    assert guard.peer(req("10.8.0.2")) == "10.8.0.2"
    assert guard.peer(req("10.8.0.2", [
        ("X-Forwarded-For", "203.0.113.10"), ("X-Forwarded-For", "203.0.113.11")
    ])) == "10.8.0.2"
    assert guard.peer(Request({"type": "http", "headers": [], "client": None})) == "unidentified-peer"
    ipv6_guard = AccessGuard(Settings(owner_token=OWNER,
                                     trusted_proxy_cidrs=("2001:db8::/120",)))
    assert ipv6_guard.peer(req("2001:db8::2", [
        ("X-Forwarded-For", "2001:db8:1::a")
    ])) == "2001:db8:1::a"


def test_proxy_shared_users_cannot_lock_out_other_users():
    from starlette.requests import Request

    guard = AccessGuard(Settings(owner_token=OWNER, trusted_proxy_cidrs=("10.8.0.0/24",)))

    def peer(ip):
        return guard.peer(Request({"type": "http",
                                   "headers": [(b"x-forwarded-for", ip.encode())],
                                   "client": ("10.8.0.9", 1234)}))

    first = peer("203.0.113.11")
    second = peer("203.0.113.12")
    for expected in (None, None, 900):
        assert guard.authenticate(first, "Bearer invalid-testing-token-1234567")[1] == expected
    assert guard.authenticate(first, "Bearer " + OWNER)[0] is None
    assert guard.authenticate(second, "Bearer " + OWNER) == ("owner", None)


def test_proxy_inflight_and_body_timeout_configuration(monkeypatch):
    import pytest

    for cidr in ("0.0.0.0/0", "2001:db8::/0", "10.8.0.8/24", "not-cidr"):
        with pytest.raises(ValueError):
            Settings(owner_token=OWNER, trusted_proxy_cidrs=(cidr,))
    with pytest.raises(ValueError):
        Settings(owner_token=OWNER, max_inflight_requests=1)
    with pytest.raises(ValueError):
        Settings(owner_token=OWNER, request_body_timeout_seconds=0)
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", OWNER)
    monkeypatch.setenv("LLM_TEXT_TRUSTED_PROXY_CIDRS", "10.8.0.0/24")
    monkeypatch.setenv("LLM_TEXT_MAX_INFLIGHT_REQUESTS", "8")
    monkeypatch.setenv("LLM_TEXT_MAX_INFLIGHT_REQUESTS_PER_PEER", "2")
    settings = Settings.from_environment()
    assert settings.trusted_proxy_cidrs == ("10.8.0.0/24",)
    assert (settings.max_inflight_requests, settings.max_inflight_requests_per_peer) == (8, 2)


def test_inflight_limiter_thread_safe_and_reclaims_slots():
    from multi_model_llm_text_ai_inference.auth_guard import InFlightLimiter

    limiter = InFlightLimiter(max_total=10, max_per_peer=2)
    with ThreadPoolExecutor(max_workers=32) as pool:
        decisions = list(pool.map(lambda i: limiter.enter("peer-" + str(i % 3)), range(60)))
    assert sum(decisions) == 60
    assert limiter.snapshot()["http_inflight_current"] == 60
    assert limiter.snapshot()["http_inflight_rejected"] == 0
    for peer in ("peer-0", "peer-1", "peer-2"):
        for _ in range(20):
            limiter.leave(peer)
    assert limiter.snapshot()["http_inflight_current"] == 0
    assert not limiter.by_peer
    assert limiter.enter("new-peer")
    limiter.leave("new-peer")


def test_http_inflight_overload_fails_fast_and_recovers():
    import asyncio
    import httpx

    async def scenario():
        settings = Settings(owner_token=OWNER, max_inflight_requests=1,
                            max_inflight_requests_per_peer=1)
        app = create_api(settings)
        entered = asyncio.Event()
        release = asyncio.Event()

        @app.get("/test/hold")
        async def hold():
            entered.set()
            await release.wait()
            return {"ok": True}

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                    base_url="http://test") as client:
            task = asyncio.create_task(client.get("/test/hold"))
            try:
                await asyncio.wait_for(entered.wait(), timeout=3)
                refused = await client.get("/health")
                assert refused.status_code == 200
                assert "retry-after" not in refused.headers
                assert refused.headers["cache-control"] == "no-cache"
            finally:
                release.set()
            assert (await task).status_code == 200
            assert (await client.get("/health")).status_code == 200
            metrics = (await client.get("/v1/ops/metrics", headers=auth())).json()
            assert metrics["http_inflight_rejected"] == 0
            assert metrics["http_inflight_current"] == 1
            assert metrics["http_inflight_peak"] >= 2

    asyncio.run(scenario())


def test_streaming_body_timeout_returns_408_without_input_leak():
    import asyncio
    import httpx

    async def slow_chunks():
        yield b'{"request_id":'
        await asyncio.sleep(0.08)
        yield b'"not-a-valid-request"}'

    async def scenario():
        app = create_api(Settings(owner_token=OWNER, request_body_timeout_seconds=0.01))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                    base_url="http://test") as client:
            response = await client.post("/v1/jobs/generations", headers=auth(),
                                         content=slow_chunks())
            assert response.status_code == 408
            assert response.headers["cache-control"] == "no-store"
            assert response.json() == {"detail": "Request body timed out"}
            metrics = (await client.get("/v1/ops/metrics", headers=auth())).json()
            assert metrics["pre_route_rejection_reasons"]["body_timeout"] == 1

    asyncio.run(scenario())


def test_postgresql_engine_bounded_pool_settings(monkeypatch):
    from multi_model_llm_text_ai_inference import database

    recorded = {}
    sentinel = object()

    def fake_create(url, **kwargs):
        recorded["url"] = url
        recorded["kwargs"] = kwargs
        return sentinel

    def fake_listens_for(target, name):
        assert target is sentinel
        assert name == "begin"
        def register(callback):
            recorded["begin"] = callback
            return callback
        return register

    monkeypatch.setattr(database.event, "listens_for", fake_listens_for)
    monkeypatch.setattr(database, "create_engine", fake_create)
    result = database.make_engine("postgresql+psycopg://localhost/fixture",
                                  pool_size=3, max_overflow=0, pool_timeout=2,
                                  statement_timeout_ms=2000, lock_timeout_ms=400)
    assert result is sentinel
    assert recorded["kwargs"]["pool_size"] == 3
    assert recorded["kwargs"]["max_overflow"] == 0
    assert recorded["kwargs"]["pool_timeout"] == 2
    assert "connect_args" not in recorded["kwargs"]
    calls = []

    class Connection:
        def exec_driver_sql(self, statement, parameters):
            calls.append((statement, parameters))

    for _ in range(2):
        recorded["begin"](Connection())
    assert calls == [(
        "SELECT set_config('statement_timeout', %s, true), "
        "set_config('lock_timeout', %s, true)", ("2000ms", "400ms"),
    )] * 2
    recorded.pop("begin")
    database.make_engine("sqlite+pysqlite:///:memory:")
    assert "pool_size" not in recorded["kwargs"]
    assert "options" not in recorded["kwargs"]["connect_args"]
    assert "begin" not in recorded


def test_postgresql_pool_configuration_is_validated(monkeypatch):
    import pytest

    for updates in (
        {"postgres_pool_size": 0},
        {"postgres_max_overflow": -1},
        {"postgres_pool_timeout_seconds": 0},
        {"postgres_statement_timeout_ms": 30},
        {"postgres_lock_timeout_ms": 30000},
    ):
        with pytest.raises(ValueError):
            Settings(owner_token=OWNER, **updates)
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", OWNER)
    monkeypatch.setenv("LLM_TEXT_POSTGRES_POOL_SIZE", "3")
    monkeypatch.setenv("LLM_TEXT_POSTGRES_MAX_OVERFLOW", "0")
    monkeypatch.setenv("LLM_TEXT_POSTGRES_POOL_TIMEOUT_SECONDS", "2")
    monkeypatch.setenv("LLM_TEXT_POSTGRES_STATEMENT_TIMEOUT_MS", "2000")
    monkeypatch.setenv("LLM_TEXT_POSTGRES_LOCK_TIMEOUT_MS", "400")
    settings = Settings.from_environment()
    assert (settings.postgres_pool_size, settings.postgres_max_overflow) == (3, 0)
    assert (settings.postgres_statement_timeout_ms, settings.postgres_lock_timeout_ms) == (2000, 400)


def test_database_pool_failure_returns_sanitized_503():
    from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

    class FailingStore:
        def metrics(self):
            raise SQLAlchemyTimeoutError("secret-pool-message")

    with TestClient(create_api(Settings(owner_token=OWNER), store=FailingStore())) as client:
        response = client.get("/v1/ops/metrics", headers=auth())
        assert response.status_code == 503
        assert response.headers["retry-after"] == "2"
        assert "secret-pool-message" not in response.text
        assert response.headers["cache-control"] == "no-store"


def test_streaming_response_keeps_inflight_slot_until_body_finishes():
    import asyncio
    import httpx
    from starlette.responses import StreamingResponse

    async def scenario():
        app = create_api(Settings(owner_token=OWNER, max_inflight_requests=1,
                                  max_inflight_requests_per_peer=1))
        entered = asyncio.Event()
        release = asyncio.Event()

        @app.get("/test/stream")
        async def stream():
            async def chunks():
                yield b"chunk-one"
                entered.set()
                await release.wait()
                yield b"chunk-two"
            return StreamingResponse(chunks(), media_type="text/plain")

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                    base_url="http://test") as client:
            pending = asyncio.create_task(client.get("/test/stream"))
            try:
                await asyncio.wait_for(entered.wait(), timeout=3)
                overloaded = await client.get("/health")
                assert overloaded.status_code == 200
                assert "retry-after" not in overloaded.headers
            finally:
                release.set()
            done = await asyncio.wait_for(pending, timeout=3)
            assert done.status_code == 200
            assert done.text == "chunk-onechunk-two"
            assert (await client.get("/health")).status_code == 200

    asyncio.run(scenario())


def test_independent_gateway_process_state_does_not_share_security_limits():
    """F-02 regression: process-local controls cannot be treated as distributed.

    A second gateway has a separate peer budget, lockout state and in-flight
    slots. This is deliberately a *negative capability* test: scaling beyond
    one gateway requires a shared limiter upstream or a new atomic backend.
    """
    from multi_model_llm_text_ai_inference.auth_guard import InFlightLimiter

    settings = Settings(owner_token=OWNER, max_requests_per_minute_per_peer=10,
                        max_requests_per_minute_per_process=10)
    first, second = AccessGuard(settings), AccessGuard(settings)
    peer = "198.51.100.33"
    assert all(first.allow_pre_auth(peer) is None for _ in range(10))
    assert first.allow_pre_auth(peer) == 60
    assert second.allow_pre_auth(peer) is None

    bad = "Bearer invalid-cpu-test-token-1234567890"
    for expected in (None, None, 900):
        assert first.authenticate(peer, bad)[1] == expected
    assert first.authenticate(peer, "Bearer " + OWNER)[0] is None
    assert second.authenticate(peer, "Bearer " + OWNER) == ("owner", None)

    slots_a, slots_b = InFlightLimiter(1, 1), InFlightLimiter(1, 1)
    assert slots_a.enter(peer)
    assert slots_a.enter(peer)
    assert slots_b.enter(peer)
    slots_a.leave(peer)
    slots_a.leave(peer)
    slots_b.leave(peer)


def test_mounted_asgi_prefix_retains_auth_security_headers_and_body_limits():
    """The mounted router and middleware must classify the same /v1 paths."""
    from starlette.applications import Starlette
    from starlette.routing import Mount

    settings = Settings(owner_token=OWNER)
    mounted = Starlette(routes=[Mount("/api", app=create_api(settings))])
    with TestClient(mounted) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/v1/models").status_code == 200
        model = "/api/v1/models/ornith_1_5_35b_a3b"
        unauthorized = client.get(model)
        assert unauthorized.status_code == 401
        assert unauthorized.headers["cache-control"] == "no-store"
        assert client.get("/api/v1/ops/metrics").status_code == 401
        authenticated = client.get(model, headers=auth())
        assert authenticated.status_code == 200
        assert authenticated.headers["cache-control"] == "no-store"
        assert client.get("/api/v1/ops/metrics", headers=auth()).status_code == 200
        assert client.post("/api/v1/jobs/generations", content=b'{}').status_code == 401
        oversized = client.post("/api/v1/jobs/generations", headers=auth(),
                                content=b"x" * (settings.max_request_bytes + 1))
        assert oversized.status_code == 422
        assert oversized.headers["cache-control"] == "no-store"
