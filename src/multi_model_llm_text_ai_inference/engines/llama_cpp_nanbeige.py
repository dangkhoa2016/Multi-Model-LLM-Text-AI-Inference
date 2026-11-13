"""Private Nanbeige Q6_K candidate adapter; imports do not start GPU."""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from urllib import error, request

from ..gpu_stage import GpuStageError
from ..registry import MODELS, resolve_model
from ..schemas import GenerationRequest, Purpose
from .llama_cpp import _observed_vram, _parse_chat_completion_response, _server_binary
from .llama_cpp_profiles import build_llama_server_command, load_profile, verify_local_weights

MODEL_ID = "nanbeige4_3_33b"
PROFILE_PATH = Path("/app/model-profiles/nanbeige_q6k.json")
WEIGHTS_PATH = Path("/weights/nanbeige/Nanbeige4.3-33B-q6_k.gguf")
LOCAL_ENDPOINT = "http://127.0.0.1:38173"


def infer_nanbeige(payload: dict) -> tuple[dict, dict]:
    """Execute one fenced-stage attempt; never retry or log raw content."""
    stage = "GPU_STAGE_PAYLOAD_INVALID"
    process = None
    try:
        data = GenerationRequest.model_validate(payload)
        if (
            resolve_model(data.model).model_id != MODEL_ID
            or data.purpose != Purpose.general_chat
            or data.response_format.type != "text"
        ):
            raise ValueError("Unqualified private deployment request")
        stage = "GPU_STAGE_WEIGHTS_VERIFY"
        profile = load_profile(PROFILE_PATH)
        model = MODELS[MODEL_ID]
        if (
            profile.model_id != MODEL_ID
            or profile.source_repo != model.checkpoint
            or profile.source_revision != model.revision
            or profile.quantization != model.quantization
            or profile.filename != WEIGHTS_PATH.name
        ):
            raise ValueError("Pinned profile mismatch")
        verify_local_weights(profile, WEIGHTS_PATH)
        stage = "GPU_STAGE_SERVER_BINARY"
        cmd = build_llama_server_command(
            profile, binary=_server_binary(), weights_path=WEIGHTS_PATH,
            context_size=0, gpu_layers=99, threads=4, batch_size=128,
            ubatch_size=128,
        )
        # Match real L40S smoke; leave the accepted Ornith adapter unchanged.
        cmd.append("--jinja")
        stage = "GPU_STAGE_SERVER_START"
        start = time.monotonic()
        process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stage = "GPU_STAGE_SERVER_READY"
        for _ in range(130):
            if process.poll() is not None:
                raise RuntimeError("Server not ready")
            try:
                with request.urlopen(LOCAL_ENDPOINT + "/health", timeout=2) as response:
                    if response.status == 200:
                        break
            except (error.URLError, TimeoutError):
                pass
            time.sleep(2)
        else:
            raise RuntimeError("Server readiness timeout")
        stage = "GPU_STAGE_INFERENCE_HTTP"
        cfg = data.generation_config
        body = json.dumps({
            "messages": [{"role": m.role, "content": m.content} for m in data.messages],
            "temperature": float(cfg.temperature), "top_p": float(cfg.top_p),
            "max_tokens": cfg.max_output_tokens, "stop": cfg.stop, "stream": False,
            # P2 synthetic acceptance only; not a public thinking policy.
            "chat_template_kwargs": {"enable_thinking": False},
        }, ensure_ascii=False).encode("utf-8")
        http_request = request.Request(
            LOCAL_ENDPOINT + "/v1/chat/completions", data=body,
            method="POST", headers={"Content-Type": "application/json"},
        )
        with request.urlopen(http_request, timeout=86400) as response:
            raw = response.read(-1)
        stage = "GPU_STAGE_RESPONSE_PARSE"
        result, input_tokens, output_tokens = _parse_chat_completion_response(raw)
        result["model"] = MODEL_ID
        stage = "GPU_STAGE_GPU_METRICS"
        return result, {
            "mock": False, "backend": "llama.cpp", "gpu": "L40S",
            "quantization": profile.quantization,
            "input_tokens": input_tokens, "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "observed_gpu_memory_mib": _observed_vram(),
            "worker_elapsed_seconds": round(time.monotonic() - start, 3),
        }
    except GpuStageError:
        raise
    except Exception:
        raise GpuStageError(stage) from None
    finally:
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
