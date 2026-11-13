"""Text-only OpenAI Chat Completions translation over durable generation jobs."""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Iterator
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr

from .jobs import JobStore
from .live_relay import LiveListener, MAX_TEXT_BYTES, PostgresLiveRelay, open_event
from .schemas import GenerationRequest, Message, ModelConfig, StrictModel


class TextPart(StrictModel):
    type: Literal["text"]
    text: StrictStr


class ChatMessage(StrictModel):
    role: Literal["developer", "system", "user", "assistant"]
    content: StrictStr | list[TextPart]


class StreamOptions(StrictModel):
    include_usage: StrictBool = False


class TextFormat(StrictModel):
    type: Literal["text"]


class ChatRequest(StrictModel):
    model: StrictStr
    messages: list[ChatMessage]
    temperature: StrictFloat | StrictInt | None = None
    top_p: StrictFloat | StrictInt | None = None
    max_tokens: StrictInt | None = None
    max_completion_tokens: StrictInt | None = None
    stop: StrictStr | list[StrictStr] | None = None
    stream: StrictBool = False
    stream_options: StreamOptions | None = None
    response_format: TextFormat | None = None
    n: Literal[1] = 1
    tools: list[dict] = Field(default_factory=list, max_length=0)
    tool_choice: Literal["none"] | None = None

    def generation(self, request_id: UUID) -> GenerationRequest:
        messages = [
            Message(
                role="system" if message.role == "developer" else message.role,
                content=message.content if isinstance(message.content, str)
                else "".join(part.text for part in message.content),
            )
            for message in self.messages
        ]
        config = {}
        for key in ("temperature", "top_p"):
            if (value := getattr(self, key)) is not None:
                config[key] = value
        max_tokens = self.max_completion_tokens
        if max_tokens is None:
            max_tokens = self.max_tokens
        if max_tokens is not None:
            config["max_output_tokens"] = max_tokens
        if self.stop is not None:
            config["stop"] = [self.stop] if isinstance(self.stop, str) else self.stop
        return GenerationRequest(request_id=request_id, model=self.model, messages=messages,
                                 model_config=ModelConfig.model_validate(config))


def error_response(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(
        {"error": {"message": message, "type": "invalid_request_error" if status < 500
                   else "server_error", "code": code}},
        status_code=status, headers=headers,
    )


def job_headers(job: dict) -> dict[str, str]:
    return {
        "Location": f'/v1/jobs/{job["job_id"]}',
        "X-Request-ID": job["request_id"],
        "X-LLM-Text-Mock": "unknown" if job["mock"] is None else str(job["mock"]).lower(),
    }


def _chunks(base: dict, text: str, finish_reason: str, usage: dict | None) -> Iterator[str]:
    data = {**base, "object": "chat.completion.chunk"}
    for delta, reason in [({"role": "assistant"}, None), ({"content": text}, None), ({}, finish_reason)]:
        chunk = {**data, "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
        yield "data: " + json.dumps(chunk) + "\n\n"
    if usage is not None:
        yield "data: " + json.dumps({**data, "choices": [], "usage": usage}) + "\n\n"
    yield "data: [DONE]\n\n"


def completed_response(job: dict, request: ChatRequest) -> JSONResponse | StreamingResponse:
    headers = job_headers(job)
    if job["mock"] is None:
        return error_response(409, "unverified_job_result", "Completed job provenance is unknown", headers)
    result = job.get("result") or {}
    text = result.get("message") if job["mock"] else result.get("text")
    if not isinstance(text, str) or not text.strip():
        return error_response(502, "invalid_job_result", "Completed job has no text result", headers)

    finish_reason = result.get("finish_reason")
    if finish_reason not in ("stop", "length", "content_filter"):
        finish_reason = "stop"
    created = datetime.fromisoformat(job["created_at"])
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    base = {"id": "chatcmpl-" + job["job_id"], "model": job["model_used"],
            "created": int(created.timestamp())}
    metrics = job.get("metrics") or {}
    prompt = metrics.get("input_tokens")
    completion = metrics.get("output_tokens")
    usage = None
    if not job["mock"] and type(prompt) is int and type(completion) is int:
        usage = {"prompt_tokens": prompt, "completion_tokens": completion,
                 "total_tokens": prompt + completion}
    if request.stream:
        include_usage = request.stream_options and request.stream_options.include_usage
        headers["X-LLM-Text-Streaming"] = "buffered"
        return StreamingResponse(_chunks(base, text, finish_reason, usage if include_usage else None),
                                 media_type="text/event-stream", headers=headers)
    response = {**base, "object": "chat.completion", "choices": [
        {"index": 0, "finish_reason": finish_reason, "message": {"role": "assistant", "content": text}},
    ]}
    if usage is not None:
        response["usage"] = usage
    return JSONResponse(response, headers=headers)


class LiveStreamingResponse(StreamingResponse):
    """Own the listener even if the response body never starts iterating."""

    def __init__(self, content: AsyncIterator[str], listener: LiveListener, headers: dict[str, str]):
        super().__init__(content, media_type="text/event-stream", headers=headers)
        self.listener = listener

    async def __call__(self, scope, receive, send):
        async def bounded_send(message):
            async with asyncio.timeout(5):
                await send(message)

        try:
            await super().__call__(scope, receive, bounded_send)
        finally:
            self.listener.close()


def live_response(job: dict, request: ChatRequest, *, listener: LiveListener,
                  store: JobStore, client: str, deadline: float) -> StreamingResponse:
    """Stream only provisional text; terminal success is exclusively durable."""
    headers = {**job_headers(job), "X-LLM-Text-Streaming": "provisional-relay"}

    async def events() -> AsyncIterator[str]:
        current: dict = job
        sent = ""
        sequence = 0
        error = 'data: {"error":{"code":"live_stream_incomplete","message":"Recover using Location."}}\n\n'
        try:
            if len(current["runs"]) != 1 or current["kind"] != "generation":
                raise ValueError("single generation required")
            run_id = current["runs"][0]["run_id"]
            created = datetime.fromisoformat(current["created_at"])
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            base = {"id": "chatcmpl-" + current["job_id"], "model": current["model_used"],
                    "created": int(created.timestamp()), "object": "chat.completion.chunk"}

            def chunk(delta: dict, reason: str | None = None) -> str:
                data = {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
                return "data: " + json.dumps(data) + "\n\n"

            token = None
            yield chunk({"role": "assistant"})
            while time.monotonic() < deadline:
                if (current is None or len(current["runs"]) != 1
                        or current["runs"][0]["run_id"] != run_id):
                    raise ValueError("live identity changed")
                if current["status"] == "completed":
                    result = current.get("result") or {}
                    final = result.get("text")
                    reason = result.get("finish_reason")
                    if (current["mock"] is not False or result.get("type") != "text"
                            or not isinstance(final, str) or not final.strip()
                            or len(final.encode()) > MAX_TEXT_BYTES or not final.startswith(sent)
                            or reason not in ("stop", "length", "content_filter")):
                        raise ValueError("terminal result mismatch")
                    metrics = current.get("metrics") or {}
                    usage = None
                    if request.stream_options and request.stream_options.include_usage:
                        prompt, output = metrics.get("input_tokens"), metrics.get("output_tokens")
                        if type(prompt) is not int or type(output) is not int or min(prompt, output) < 0:
                            raise ValueError("terminal usage invalid")
                        usage = {"prompt_tokens": prompt, "completion_tokens": output,
                                 "total_tokens": prompt + output}
                    if final != sent:
                        yield chunk({"content": final[len(sent):]})
                    yield chunk({}, reason)
                    if usage is not None:
                        yield "data: " + json.dumps({**base, "choices": [], "usage": usage}) + "\n\n"
                    yield "data: [DONE]\n\n"
                    return
                if current["status"] not in ("queued", "dispatching", "running"):
                    break
                envelopes = await asyncio.wait_for(
                    asyncio.to_thread(listener.receive), max(0, deadline - time.monotonic()))
                if envelopes:
                    if token is None:
                        token = await asyncio.wait_for(asyncio.to_thread(
                            PostgresLiveRelay.owned_attempt, store, client, current["job_id"], run_id),
                            max(0, deadline - time.monotonic()))
                    if token is None:
                        raise ValueError("live attempt unavailable")
                    for envelope in envelopes:
                        seq, delta = open_event(listener.address, run_id, token, envelope)
                        if seq != sequence or len((sent + delta).encode()) > MAX_TEXT_BYTES:
                            raise ValueError("live stream gap or limit")
                        sent += delta
                        sequence += 1
                        yield chunk({"content": delta})
                next_job = await asyncio.wait_for(asyncio.to_thread(
                    store.get, client, job["job_id"]), max(0, deadline - time.monotonic()))
                if next_job is None:
                    raise ValueError("live job unavailable")
                current = next_job
        except Exception:
            # Never expose database/provider diagnostics or issue DONE on an
            # uncertain outcome. The authenticated durable job remains recoverable.
            pass
        yield error

    return LiveStreamingResponse(events(), listener, headers)
