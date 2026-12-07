"""Actual local API + SQLite JobStore; fake provider and native responses only."""
from __future__ import annotations

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, make_engine, make_session_factory
from multi_model_llm_text_ai_inference.jobs import JobStore
from multi_model_llm_text_ai_inference.native_protocol import (
    NANBEIGE, NativeFailure, registered_schema, text_request, validate_structured,
)
from multi_model_llm_text_ai_inference.native_worker import NativeWorker
from multi_model_llm_text_ai_inference.registry import MODELS

OWNER = "synthetic-native-owner-token-012345"
MODELS_CPP = tuple(key for key, model in MODELS.items() if model.runtime == "llama.cpp")


def payload(model):
    return {"request_id": str(uuid4()), "model": model, "purpose": "general_chat",
            "messages": [{"role": "user", "content": "Synthetic fixture"}],
            "response_format": {"type": "text"},
            "model_config": {"max_output_tokens": 48, "temperature": 0}}


class FixtureRuntime:
    def __init__(self, *, broken=False, identity_failure=False, content="READY"):
        self.content = content
        self.calls = []
        self.broken = broken
        self.identity_failure = identity_failure

    @asynccontextmanager
    async def completion(self, body):
        self.calls.append(body)
        rows = [
            {"choices": [{"index": 0, "delta": {"content": self.content}}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 2, "total_tokens": 14},
             "timings": {"prompt_n": 10, "prompt_ms": 50, "predicted_n": 2, "predicted_ms": 20}},
        ]
        raw = "".join("data: " + json.dumps(row) + "\n\n" for row in rows)
        if not self.broken:
            raw += "data: [DONE]\n\n"
        yield httpx.Response(200, headers={"content-type": "text/event-stream"}, content=raw.encode())
        if self.identity_failure:
            raise RuntimeError("synthetic final identity failure")

    async def aclose(self):
        pass


@pytest.mark.parametrize("model", MODELS_CPP)
@pytest.mark.parametrize("mode", ["ok", "broken", "identity"])
def test_actual_jobstore_native_worker(monkeypatch, model, mode):
    monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)
    settings = Settings(mode="modal", owner_token=OWNER, enabled_models=(model,),
                        gpu_worker_environment="fixture-native-environment")
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), settings)
    calls = []
    route = settings.resolve_route(model)
    def from_name(app, name, *, environment_name):
        assert (app, name, environment_name) == (
            route.worker_app, route.worker_function, route.worker_environment)
        def spawn(*args):
            calls.append(args)
            return SimpleNamespace(object_id="synthetic-provider-call")
        return SimpleNamespace(spawn=spawn)
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        Function=SimpleNamespace(from_name=from_name)))
    runtime = FixtureRuntime(broken=mode=="broken", identity_failure=mode=="identity")
    worker = NativeWorker(runtime, model_id=model, measure_vram=lambda: 0)
    headers = {"Authorization": "Bearer " + OWNER}
    try:
        with TestClient(create_api(settings, store=store)) as client:
            request = payload(model)
            created = client.post("/v1/jobs/generations", headers=headers, json=request)
            assert created.status_code == 202, created.text
            job = created.json()
            assert len(calls) == 1
            assert client.post("/v1/jobs/generations", headers=headers, json=request).status_code == 200
            assert len(calls) == 1
            run_id, token, normalized = calls[0]
            async def execute():
                args = dict(app=route.worker_app, function=route.worker_function,
                            environment=route.worker_environment)
                assert not await worker.run(store, run_id, "invalid", normalized, **args)
                assert not runtime.calls
                assert await worker.run(store, run_id, token, normalized, **args) == (mode=="ok")
                assert len(runtime.calls) == 1
                assert not await worker.run(store, run_id, token, normalized, **args)
                assert len(runtime.calls) == 1
                await worker.aclose()
            asyncio.run(execute())
            found = client.get("/v1/jobs/" + job["job_id"], headers=headers).json()
            assert found["status"] == ("completed" if mode=="ok" else "execution_uncertain")
            if mode=="ok":
                assert found["result"]["text"] == "READY"
                assert found["model_used"] == model
                assert found["metrics"]["reading_tokens_per_s"] == 200
                assert found["metrics"]["decode_tokens_per_s"] == 50
                assert found["metrics"]["engine_ttft_ms"] == 50
                assert found["metrics"]["engine_tpot_ms"] == 20
                assert found["runs"][0]["metrics"] == found["metrics"]
            else:
                assert not found.get("result")
    finally:
        engine.dispose()


def test_strata_not_treated_as_llamacpp():
    with pytest.raises(ValueError):
        text_request(payload("qwen3p8_flash_next"), "qwen3p8_flash_next")


def test_registered_schema_and_semantic_validation():
    assert registered_schema()["title"] == "FinanceQueryPlan"
    expected = {"schema_version": "finance_query_plan_v1", "intent": "filter_transactions",
                "filters": {"kind": "expense", "from_date": "2026-10-01",
                            "to_date": "2026-10-31", "tag_keys": ["groceries"],
                            "amount_min": "250000", "amount_min_inclusive": False},
                "limit": 20, "sort": {"field": "amount", "direction": "desc"},
                "requires_clarification": False}
    terminal = {"finish_reason": "stop"}
    actual = validate_structured(json.dumps(expected), terminal, expected_synthetic=expected)
    assert actual["filters"]["amount_min_inclusive"] is False
    wrong = {**expected, "filters": {**expected["filters"], "amount_min_inclusive": True}}
    with pytest.raises(NativeFailure, match="structured_semantic_mismatch"):
        validate_structured(json.dumps(wrong), terminal, expected_synthetic=expected)
    with pytest.raises(NativeFailure, match="structured_json_rejected"):
        validate_structured('{"filters":{},"filters":{}}', terminal)
    with pytest.raises(NativeFailure, match="structured_incomplete"):
        validate_structured(json.dumps(expected), {"finish_reason": "length"})


def test_structured_admission_remains_closed():
    from multi_model_llm_text_ai_inference.dispatcher import validate_gpu_payload
    request = payload(NANBEIGE)
    request["response_format"] = {"type": "json_schema", "schema_id": "finance_query_plan_v1"}
    assert not validate_gpu_payload(request, model_id=NANBEIGE)


@pytest.mark.parametrize("valid", [True, False])
def test_structured_job_commits_only_valid_native_result(monkeypatch, valid):
    settings = Settings(mode="modal", owner_token=OWNER, enabled_models=(NANBEIGE,),
                        gpu_worker_environment="fixture-native-environment")
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    store = JobStore(make_session_factory(engine), settings)
    route = settings.resolve_route(NANBEIGE)
    calls = []

    def spawn(*args):
        calls.append(args)
        return SimpleNamespace(object_id="synthetic-provider-call")

    monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(Function=SimpleNamespace(
        from_name=lambda *args, **kwargs: SimpleNamespace(spawn=spawn))))
    plan = {"schema_version": "finance_query_plan_v1", "intent": "filter_transactions",
            "filters": {"kind": "expense"}, "limit": 20,
            "sort": {"field": "amount", "direction": "desc"}, "requires_clarification": False}
    runtime = FixtureRuntime(content=json.dumps(plan) if valid else '{"limit":20,"limit":30}')
    worker = NativeWorker(runtime, model_id=NANBEIGE, measure_vram=lambda: 0)
    request = payload(NANBEIGE)
    request.update(purpose="query_planning",
                   response_format={"type": "json_schema", "schema_id": "finance_query_plan_v1"},
                   context={"today": "2026-11-15", "timezone": "Asia/Ho_Chi_Minh", "locale": "vi"})
    headers = {"Authorization": "Bearer " + OWNER}
    try:
        with TestClient(create_api(settings, store=store)) as client:
            created = client.post("/v1/jobs/generations", headers=headers, json=request)
            assert created.status_code == 202, created.text
            [call] = calls

            async def execute():
                identity = dict(app=route.worker_app, function=route.worker_function,
                                environment=route.worker_environment)
                tampered = {**call[2], "context": {**request["context"], "today": "2026-10-15"}}
                assert not await worker.run(store, *call[:2], tampered, **identity)
                assert await worker.run(store, *call, **identity) is valid
                assert not await worker.run(store, *call, **identity)
                await worker.aclose()

            asyncio.run(execute())
            [body] = runtime.calls
            assert body["grammar"]
            assert "2026-11-15" in body["messages"][0]["content"]
            result = client.get("/v1/jobs/" + created.json()["job_id"], headers=headers).json()
            if valid:
                assert result["status"] == "completed"
                assert result["result"]["type"] == "json"
                assert result["result"]["json"]["filters"]["kind"] == "expense"
            else:
                assert result["status"] == "execution_uncertain"
                assert result["result"] is None
    finally:
        engine.dispose()
