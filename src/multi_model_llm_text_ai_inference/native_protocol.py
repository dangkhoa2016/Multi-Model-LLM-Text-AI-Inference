"""Bounded native SSE and registered structured-result validation.

No provider resource, launch command, credentials or database access.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import AsyncIterator
from typing import Any

import httpx
from pydantic import ValidationError

from .telemetry import llama_slot_metrics
from .registry import MODELS, resolve_model
from .schemas import GenerationRequest, Purpose, SCHEMA_VALIDATORS

SCHEMA_ID = "finance_query_plan_v1"
SCHEMA_SHA = "9dd1bc976e19fb5104819b6a4b02a8085dd02fd315e06c89c2da1a7b3c89881e"
GRAMMAR_SHA = "392bbb765054084bb623b37ef07ebbdd28deaa35af529f0aefbbc705145ea533"
NANBEIGE = "nanbeige4_3_33b"
MAX_STREAM = 2 * 1024 * 1024
MAX_LINE = 262144
MAX_TEXT = 65536
SAFE_FIELDS = frozenset({
    "schema_version", "intent", "filters", "sort", "limit", "requires_clarification",
    "kind", "from_date", "to_date", "tag_keys", "amount_min", "amount_max",
    "amount_min_inclusive", "amount_max_inclusive", "field", "direction",
})


class NativeFailure(RuntimeError):
    def __init__(self, code: str, **diagnostic: Any):
        super().__init__(code)
        self.code = code
        self.diagnostic = diagnostic


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def strict_object(value: bytes | str) -> dict:
    def unique(items):
        obj = {}
        for key, item in items:
            if key in obj:
                raise ValueError("duplicate property")
            obj[key] = item
        return obj

    def nonfinite(_value):
        raise ValueError("nonfinite number")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("nonfinite number")
        return number

    obj = json.loads(value, object_pairs_hook=unique, parse_constant=nonfinite,
                     parse_float=finite_float)
    if not isinstance(obj, dict):
        raise ValueError("object required")
    return obj


def registered_schema() -> dict:
    schema = SCHEMA_VALIDATORS[SCHEMA_ID].model_json_schema()
    if hashlib.sha256(canonical(schema)).hexdigest() != SCHEMA_SHA:
        raise NativeFailure("registered_schema_drift")
    return schema


def text_request(payload: dict, model_id: str) -> dict:
    data = GenerationRequest.model_validate(payload)
    cfg = data.generation_config
    if (model_id not in MODELS or MODELS[model_id].runtime != "llama.cpp"
            or resolve_model(data.model, allowed_optional_id=model_id).model_id != model_id
            or data.purpose != Purpose.general_chat or data.response_format.type != "text"):
        raise ValueError("unqualified native text request")
    body: dict[str, Any] = {
        "messages": [m.model_dump() for m in data.messages],
        "temperature": cfg.temperature, "top_p": cfg.top_p,
        "max_tokens": cfg.max_output_tokens, "stream": True,
        "stream_options": {"include_usage": True}, "cache_prompt": False, "seed": 17,
    }
    if cfg.stop:
        body["stop"] = cfg.stop
    if model_id == NANBEIGE:
        body["chat_template_kwargs"] = {"enable_thinking": False}
    return body


def supports_structured_request(data: GenerationRequest, execution_mode: str | None) -> bool:
    cfg = data.generation_config
    return (execution_mode == "modal-gpu-nanbeige-q8"
            and resolve_model(data.model).model_id == NANBEIGE
            and data.response_format.schema_id == SCHEMA_ID
            and data.purpose == Purpose.query_planning and data.context is not None
            and not cfg.stop and 1 <= cfg.max_output_tokens <= 512)


def structured_request(payload: dict, grammar: bytes) -> dict:
    data = GenerationRequest.model_validate(payload)
    cfg = data.generation_config
    if not supports_structured_request(data, "modal-gpu-nanbeige-q8") or data.context is None:
        raise NativeFailure("unqualified_structured_request")
    if len(grammar) > 16384 or hashlib.sha256(grammar).hexdigest() != GRAMMAR_SHA:
        raise NativeFailure("registered_grammar_drift")
    schema = registered_schema()
    messages = [m.model_dump() for m in data.messages]
    hint = ("Return only a complete JSON object matching this registered schema. "
            "Use explicit null for unused nullable fields, no Markdown, and keep "
            "amount comparisons and inclusive flags consistent. Extract every explicit "
            "constraint from the user's request before choosing defaults. "
            "Map income or expense terminology to filters.kind; copy explicitly named "
            "tag keys into filters.tag_keys, preserving their spelling. Put an explicitly "
            "requested maximum number of transactions in limit; use the schema default "
            "only when the user gives no limit. Keep date ranges and sort direction "
            "consistent with the request. Do not omit any explicit filter or silently "
            "broaden the requested query. The schema is: "
            + canonical(schema).decode("utf-8")
            + "\nResolve relative dates using this reference context (today, timezone, locale): "
            + canonical(data.context.model_dump(mode="json")).decode("utf-8"))
    if messages and messages[0]["role"] == "system":
        messages[0] = {"role": "system", "content": messages[0]["content"] + "\n\n" + hint}
    else:
        messages.insert(0, {"role": "system", "content": hint})
    return {
        "messages": messages, "temperature": cfg.temperature, "top_p": cfg.top_p,
        "max_tokens": cfg.max_output_tokens, "stream": True,
        "stream_options": {"include_usage": True}, "cache_prompt": False, "seed": 17,
        "chat_template_kwargs": {"enable_thinking": False},
        "grammar": grammar.decode("utf-8"),
    }


async def native_events(response: httpx.Response, max_output: int) -> AsyncIterator[tuple[str, Any]]:
    media = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if response.status_code != 200 or media != "text/event-stream":
        raise NativeFailure("native_http_sse", status=response.status_code)
    buf = b""
    total = output = 0
    finish = usage = None
    timing_metrics: dict[str, Any] = {}
    done = False
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > MAX_STREAM:
            raise NativeFailure("native_stream_cap")
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            line = line.rstrip(b"\r")
            if len(line) > MAX_LINE:
                raise NativeFailure("native_line_cap")
            if not line or line.startswith(b":"):
                continue
            if done or not line.startswith(b"data:"):
                raise NativeFailure("native_sse_protocol")
            raw = line[5:].strip()
            if raw == b"[DONE]":
                done = True
                continue
            try:
                obj = strict_object(raw)
                if "error" in obj:
                    raise NativeFailure("native_error_event")
                if obj.get("usage") is not None:
                    if usage is not None or finish is None:
                        raise NativeFailure("native_usage_order")
                    usage = obj["usage"]
                    timing_metrics = llama_slot_metrics(obj.get("timings"))
                choices = obj.get("choices", [])
                if not isinstance(choices, list) or len(choices) > 1:
                    raise NativeFailure("native_choice")
                for choice in choices:
                    if not isinstance(choice, dict) or type(choice.get("index", 0)) is not int or choice.get("index", 0) != 0:
                        raise NativeFailure("native_choice")
                    delta = choice.get("delta", {})
                    if not isinstance(delta, dict):
                        raise NativeFailure("native_delta")
                    content = delta.get("content")
                    if content is not None and not isinstance(content, str):
                        raise NativeFailure("native_content")
                    if content:
                        if finish is not None:
                            raise NativeFailure("native_content_after_finish")
                        output += len(content.encode("utf-8"))
                        if output > MAX_TEXT:
                            raise NativeFailure("native_output_cap")
                        yield "content", content
                    reason = choice.get("finish_reason")
                    if reason is not None:
                        if finish is not None or reason not in ("stop", "length", "content_filter"):
                            raise NativeFailure("native_finish")
                        finish = reason
            except (ValueError, TypeError, KeyError, RecursionError) as exc:
                raise NativeFailure("native_event_invalid") from exc
        if len(buf) > MAX_LINE:
            raise NativeFailure("native_line_cap")
    if not done or buf.strip() or not output or finish is None or not isinstance(usage, dict):
        raise NativeFailure("native_incomplete")
    m, n, t = (usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
    if not (type(m) is int and type(n) is int and type(t) is int
            and m > 0 and 0 < n <= max_output and m + n == t <= 16384):
        raise NativeFailure("native_usage")
    terminal = {"finish_reason": finish, "usage": {
        "prompt_tokens": m, "completion_tokens": n, "total_tokens": t}}
    if timing_metrics:
        terminal["timing_metrics"] = timing_metrics
    yield "terminal", terminal


def validate_structured(text: str, terminal: dict, *, expected_synthetic: dict | None = None) -> dict:
    registered_schema()
    raw = text.encode("utf-8")
    witness = {"output_bytes": len(raw), "output_sha256": hashlib.sha256(raw).hexdigest()}
    if len(raw) > MAX_TEXT or terminal.get("finish_reason") != "stop":
        raise NativeFailure("structured_incomplete", **witness)
    try:
        strict_object(raw)
    except json.JSONDecodeError as exc:
        raise NativeFailure("structured_json_syntax", position=exc.pos, **witness) from None
    except (ValueError, RecursionError):
        raise NativeFailure("structured_json_rejected", **witness) from None
    validator = SCHEMA_VALIDATORS[SCHEMA_ID]
    try:
        normalized = validator.model_validate_json(raw, strict=True).model_dump(mode="json")
    except ValidationError as exc:
        fields = [{"location": [x if type(x) is int or (isinstance(x, str) and x in SAFE_FIELDS)
                                else "<redacted>" for x in e["loc"]][:8], "type": e["type"][:80]}
                  for e in exc.errors(include_input=False, include_context=False, include_url=False)[:12]]
        raise NativeFailure("structured_schema_invalid", fields=fields, **witness) from None
    if expected_synthetic is not None:
        expected = validator.model_validate_json(canonical(expected_synthetic), strict=True).model_dump(mode="json")
        if expected != normalized:
            raise NativeFailure("structured_semantic_mismatch", **witness)
    return normalized
