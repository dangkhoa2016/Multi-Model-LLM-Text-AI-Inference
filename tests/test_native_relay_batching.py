"""Bounded provisional-relay coalescing over the real durable JobStore."""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest

from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, make_engine, make_session_factory
from multi_model_llm_text_ai_inference.jobs import JobStore
from multi_model_llm_text_ai_inference.native_protocol import NANBEIGE
from multi_model_llm_text_ai_inference.native_worker import NativeWorker
from multi_model_llm_text_ai_inference.schemas import GenerationRequest
from test_native_durable_binding import OWNER, payload


class ManyDeltaRuntime:
    def __init__(self, tokens: list[str]):
        self.tokens = tokens
        self.calls = []

    @asynccontextmanager
    async def completion(self, body):
        self.calls.append(body)
        rows = [{"choices": [{"index": 0, "delta": {"content": token}}]} for token in self.tokens]
        rows.append({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
        rows.append({"choices": [], "usage": {
            "prompt_tokens": 12, "completion_tokens": len(self.tokens),
            "total_tokens": 12 + len(self.tokens),
        }})
        raw = "".join("data: " + json.dumps(row) + "\n\n" for row in rows) + "data: [DONE]\n\n"
        yield httpx.Response(200, headers={"content-type": "text/event-stream"}, content=raw.encode())

    async def aclose(self):
        pass


class RecordingRelay:
    def __init__(self):
        self.calls: list[tuple[int, str]] = []

    def publish(self, store, run_id, token, sequence, delta):
        self.calls.append((sequence, delta))
        return sequence + max(1, (len(delta.encode()) + 511) // 512)


def _store():
    settings = Settings(mode="modal", owner_token=OWNER, enabled_models=(NANBEIGE,),
                        gpu_worker_environment="fixture-relay-environment")
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return settings, engine, JobStore(make_session_factory(engine), settings)


def test_provisional_deltas_are_coalesced_and_tail_flushed():
    tokens = ["ab"] * 39 + ["Z"]
    settings, engine, store = _store()
    route = settings.resolve_route(NANBEIGE)
    relay = RecordingRelay()
    runtime = ManyDeltaRuntime(tokens)
    worker = NativeWorker(runtime, model_id=NANBEIGE, measure_vram=lambda: 0, live_relay=relay)

    async def execute():
        data = GenerationRequest.model_validate(payload(NANBEIGE)).model_dump(
            mode="json", by_alias=True)
        job, created = store.submit(
            client_id="owner", request_id=data["request_id"], idempotency_key=None,
            payload=data, models=[NANBEIGE], kind="generation")
        assert created
        run_id = store.queued_run_ids(job["job_id"])[0]
        token = store.claim_run(run_id, expected_job_id=job["job_id"], expected_route=route)
        assert token
        try:
            assert await worker.run(
                store, run_id, token, data, app=route.worker_app,
                function=route.worker_function, environment=route.worker_environment)
        finally:
            await worker.aclose()
        saved = store.get("owner", job["job_id"])
        assert saved["status"] == "completed"
        assert saved["result"]["text"] == "".join(tokens)
        return saved

    try:
        saved = asyncio.run(execute())
    finally:
        engine.dispose()

    published = "".join(delta for _, delta in relay.calls)
    assert published == saved["result"]["text"]
    assert relay.calls[0][1] == tokens[0]
    assert len(relay.calls) < len(tokens)
    expected = 0
    for sequence, delta in relay.calls:
        assert sequence == expected
        expected += max(1, (len(delta.encode()) + 511) // 512)


def test_chat_wait_setting_is_bounded_and_env_tunable(monkeypatch):
    with pytest.raises(ValueError):
        Settings(owner_token=OWNER, chat_wait_seconds=5)
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", OWNER)
    with pytest.raises(ValueError):
        Settings(owner_token=OWNER, chat_wait_seconds=241)
    monkeypatch.setenv("LLM_TEXT_CHAT_WAIT_SECONDS", "120")
    assert Settings.from_environment().chat_wait_seconds == 120
