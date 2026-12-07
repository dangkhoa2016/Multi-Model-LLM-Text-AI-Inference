"""Real Redis, multiple independent guard instances, no GPU/cloud calls."""
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import ConnectionError

from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.autoscaling import container_limits
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.redis_guard import RedisAccessGuard
from conftest import OWNER


@pytest.fixture
def shared_settings():
    url = os.getenv("LLM_TEXT_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set LLM_TEXT_TEST_REDIS_URL for real Redis integration")
    settings = Settings(owner_token=OWNER, redis_url=url, redis_namespace="test-" + uuid4().hex,
                        max_requests_per_minute_per_peer=10,
                        max_requests_per_minute_per_process=20)
    client = Redis.from_url(url)
    client.ping()
    try:
        yield settings
    finally:
        keys = list(client.scan_iter(match="llm-text:{" + settings.redis_namespace + "}:*"))
        if keys:
            client.delete(*keys)
        client.close()


def test_shared_public_rate_limit_atomic(shared_settings):
    guards = [RedisAccessGuard(shared_settings) for _ in range(4)]
    with ThreadPoolExecutor(max_workers=16) as pool:
        decisions = list(pool.map(lambda i: guards[i % 4].allow_pre_auth("same"), range(64)))
    assert decisions.count(None) == 10
    assert decisions.count(60) == 54
    assert sum(guards[i % 4].allow_pre_auth("other-" + str(i)) is None
               for i in range(30)) == 10


def test_shared_auth_lockout_and_success_reset(shared_settings):
    a, b = RedisAccessGuard(shared_settings), RedisAccessGuard(shared_settings)
    assert a.authenticate("peer", "invalid") == (None, None)
    assert b.authenticate("peer", "invalid") == (None, None)
    assert a.authenticate("peer", "Bearer " + OWNER) == ("owner", None)
    assert b.authenticate("peer", "invalid") == (None, None)
    assert a.authenticate("peer", "invalid") == (None, None)
    assert b.authenticate("peer", "invalid") == (None, 900)
    c = RedisAccessGuard(shared_settings)
    who, retry = c.authenticate("peer", "Bearer " + OWNER)
    assert who is None and 1 <= retry <= 900


def test_two_gateway_instances_share_budget_and_fail_closed(shared_settings, monkeypatch):
    a, b = create_api(shared_settings), create_api(shared_settings)
    with TestClient(a) as first, TestClient(b) as second:
        for _ in range(5):
            assert first.get("/health").status_code == 200
            assert second.get("/health").status_code == 200
        assert first.get("/health").status_code == 429
        assert second.get("/health").status_code == 429

        def unavailable(*args, **kwargs):
            raise ConnectionError("private backend details")

        monkeypatch.setattr(a.state.guard.redis, "execute_command", unavailable)
        for path in ("/health", "/v1/ops/metrics"):
            response = first.get(path, headers={"Authorization": "Bearer " + OWNER})
            assert response.status_code == 503
            assert "private backend details" not in response.text
            assert response.headers["retry-after"] == "2"


def test_hosted_guard_requires_tls_before_db_connection(monkeypatch):
    from multi_model_llm_text_ai_inference.api import production_app
    monkeypatch.setenv("LLM_TEXT_DATABASE_URL", "postgresql+psycopg://localhost/example")
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", OWNER)
    monkeypatch.setenv("LLM_TEXT_MODE", "mock")
    for url in ("", "redis://localhost:6379"):
        monkeypatch.setenv("LLM_TEXT_REDIS_URL", url)
        with pytest.raises(ValueError, match="Hosted gateway requires explicit TLS"):
            production_app()


def test_redis_config_errors_do_not_expose_secret():
    with pytest.raises(ValueError) as exc:
        Settings(owner_token=OWNER, redis_url="rediss://:sensitive@localhost?ssl_cert_reqs=none")
    assert "sensitive" not in str(exc.value)
    assert "sensitive" not in repr(Settings(owner_token=OWNER, redis_url="rediss://:sensitive@localhost"))
    with pytest.raises(ValueError, match="namespace"):
        replace(Settings(owner_token=OWNER), redis_namespace="bad{namespace}")


@pytest.mark.parametrize("component", ["GATEWAY", "QWEN", "ORNITH", "NANBEIGE", "MUSE"])
def test_container_scaling_config(component, monkeypatch):
    prefix = f"LLM_TEXT_{component}_"
    monkeypatch.delenv(prefix + "MIN_CONTAINERS", raising=False)
    monkeypatch.delenv(prefix + "MAX_CONTAINERS", raising=False)
    assert container_limits(component) == {"min_containers": 0, "max_containers": 1}
    monkeypatch.setenv(prefix + "MAX_CONTAINERS", "7")
    assert container_limits(component) == {"min_containers": 0, "max_containers": 7}
    monkeypatch.setenv(prefix + "MIN_CONTAINERS", "8")
    with pytest.raises(ValueError, match="scaling"):
        container_limits(component)
