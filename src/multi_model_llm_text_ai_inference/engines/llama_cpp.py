"""Shared native engine helpers for binary discovery, GPU observations and response parsing."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from ..gpu_stage import GpuStageError


def _server_binary() -> str:
    result = shutil.which("llama-server")
    if result:
        return result
    for name in ("/app/llama-server", "/app/build/bin/llama-server",
                 "/usr/local/bin/llama-server"):
        if Path(name).is_file():
            return name
    raise RuntimeError("CUDA image lacks llama-server")


def _observed_vram() -> int:
    line = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.used",
         "--format=csv,noheader,nounits"],
        timeout=10, text=True,
    ).strip()
    return int(line.splitlines()[0].strip())


def observed_gpu_name() -> str | None:
    """Report an observed device, not a requested GPU type. No probe at import."""
    try:
        raw = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            timeout=3, text=True, stderr=subprocess.DEVNULL,
        )
        devices = [line.strip().removeprefix("NVIDIA ") for line in raw.splitlines() if line.strip()]
        return devices[0] if (len(devices) == 1 and 1 <= len(devices[0]) <= 128
                              and devices[0].isascii() and devices[0].isprintable()) else None
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return None


def _parse_chat_completion_response(response_bytes: bytes) -> tuple[dict, int, int]:
    """Extract text and token counts; report only allowlisted diagnostic codes."""
    try:
        answer = json.loads(response_bytes)
    except (ValueError, UnicodeDecodeError):
        raise GpuStageError("GPU_STAGE_RESPONSE_JSON_INVALID") from None

    if not isinstance(answer, dict):
        raise GpuStageError("GPU_STAGE_RESPONSE_CHOICES_INVALID")
    choices = answer.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise GpuStageError("GPU_STAGE_RESPONSE_CHOICES_INVALID")
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict):
        raise GpuStageError("GPU_STAGE_RESPONSE_CHOICES_INVALID")
    content = message.get("content")
    if content is None or (isinstance(content, str) and not content.strip()):
        # This is an allowlisted, bounded structural diagnostic only.
        # Never read, return, persist or log the reasoning content itself.
        content_kind = "NULL" if content is None else "BLANK"
        finish = choice.get("finish_reason")
        finish_kind = "LENGTH" if finish == "length" else (
            "STOP" if finish == "stop" else "OTHER"
        )
        reasoning = message.get("reasoning_content")
        has_reasoning = isinstance(reasoning, str) and bool(reasoning.strip())
        reasoning_kind = "REASONING" if has_reasoning else "NO_REASONING"
        raise GpuStageError(
            f"GPU_STAGE_RESPONSE_EMPTY_{content_kind}_{finish_kind}_{reasoning_kind}"
        )
    if not isinstance(content, str):
        raise GpuStageError("GPU_STAGE_RESPONSE_CONTENT_INVALID")

    usage = answer.get("usage")
    if usage is None:
        usage = {}
    if not isinstance(usage, dict):
        raise GpuStageError("GPU_STAGE_RESPONSE_USAGE_INVALID")

    def count_tokens(name: str) -> int:
        raw = usage.get(name)
        if raw is None:
            return 0
        if isinstance(raw, bool):
            raise GpuStageError("GPU_STAGE_RESPONSE_USAGE_INVALID")
        if isinstance(raw, int):
            count = raw
        elif isinstance(raw, str) and raw.isdecimal():
            count = int(raw)
        else:
            raise GpuStageError("GPU_STAGE_RESPONSE_USAGE_INVALID")
        if count < 0:
            raise GpuStageError("GPU_STAGE_RESPONSE_USAGE_INVALID")
        return count

    input_tokens = count_tokens("prompt_tokens")
    output_tokens = count_tokens("completion_tokens")
    return {
        "type": "text", "text": content,
        "model": "ornith_1_5_35b_a3b",
        "finish_reason": choice.get("finish_reason"),
    }, input_tokens, output_tokens
