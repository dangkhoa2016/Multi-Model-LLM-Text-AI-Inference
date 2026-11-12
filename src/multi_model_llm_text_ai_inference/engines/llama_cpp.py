"""Private localhost llama.cpp adapter for the isolated Ornith private GPU worker.

No public HTTP listener or stdout containing prompts. This adapter is never
called by the default CPU/mock gateway.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path
from urllib import error, request

from ..schemas import GenerationRequest
from ..gpu_stage import GpuStageError

MODEL_PATH = Path("/weights/ornith-q6k/Ornith-1.5-35B-Q6_K.gguf")
EXPECTED_BYTES = 29208731392
EXPECTED_SHA256 = "15d4658bbfc9c6034621729c15bbb50662c82b32a7ddd9624a1e545a74bdbb4b"
LOCAL_ENDPOINT = "http://127.0.0.1:38173"


def _verify_weights(path: Path) -> None:
    if not path.is_file() or path.stat().st_size != EXPECTED_BYTES:
        raise RuntimeError("Pinned Ornith Q6_K model is missing or incomplete")
    checksum = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            checksum.update(block)
    if checksum.hexdigest() != EXPECTED_SHA256:
        raise RuntimeError("Pinned model SHA-256 mismatch")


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


def infer_ornith(payload: dict) -> tuple[dict, dict]:
    """Execute exactly one bounded request with allowlisted failure stages.

    Never store exception messages, response bodies, prompts or stack traces.
    """
    stage = "GPU_STAGE_PAYLOAD_INVALID"
    process = None
    try:
        data = GenerationRequest.model_validate(payload)
        config = data.generation_config

        stage = "GPU_STAGE_WEIGHTS_VERIFY"
        _verify_weights(MODEL_PATH)
        stage = "GPU_STAGE_SERVER_BINARY"
        binary = _server_binary()

        command = [
            binary, "-m", str(MODEL_PATH),
            "--host", "127.0.0.1", "--port", "38173",
            "--ctx-size", "0", "--n-gpu-layers", "99",
            "--parallel", "1", "--threads", "4",
            "--batch-size", "128", "--ubatch-size", "128",
        ]
        started = time.monotonic()
        stage = "GPU_STAGE_SERVER_START"
        # Discard stdout/stderr; llama.cpp can log raw prompt text.
        process = subprocess.Popen(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        stage = "GPU_STAGE_SERVER_READY"
        for _ in range(130):
            if process.poll() is not None:
                raise RuntimeError("Server exited before readiness")
            try:
                with request.urlopen(LOCAL_ENDPOINT + "/health", timeout=2) as response:
                    if response.status == 200:
                        break
            except (error.URLError, TimeoutError):
                pass
            time.sleep(2)
        else:
            raise RuntimeError("Server readiness timed out")

        stage = "GPU_STAGE_INFERENCE_HTTP"
        message_body = json.dumps({
            "messages": [
                {"role": item.role, "content": item.content}
                for item in data.messages
            ],
            "temperature": float(config.temperature),
            "top_p": float(config.top_p),
            "max_tokens": config.max_output_tokens,
            "stop": config.stop,
            "stream": False,
        }, ensure_ascii=False).encode("utf-8")
        call = request.Request(
            LOCAL_ENDPOINT + "/v1/chat/completions",
            data=message_body, method="POST",
            headers={"Content-Type": "application/json"},
        )
        with request.urlopen(call, timeout=86400) as response:
            response_bytes = response.read(-1)

        stage = "GPU_STAGE_RESPONSE_PARSE"
        result, input_tokens, output_tokens = _parse_chat_completion_response(
            response_bytes,
        )

        stage = "GPU_STAGE_GPU_METRICS"
        metrics = {
            "mock": False, "backend": "llama.cpp", "gpu": "L40S",
            "quantization": "Q6_K",
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "observed_gpu_memory_mib": _observed_vram(),
            "worker_elapsed_seconds": round(time.monotonic() - started, 3),
        }
        return result, metrics
    except GpuStageError:
        # The parser already replaced untrusted failure text with a fixed code.
        raise
    except Exception:
        # Hide original exception text; it can contain payload/provider data.
        raise GpuStageError(stage) from None
    finally:
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
