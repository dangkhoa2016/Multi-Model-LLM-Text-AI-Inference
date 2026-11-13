"""Private Q8 GGUF adapters; existing Q6_K inference remains untouched."""
from __future__ import annotations
import json
import subprocess
import time
from pathlib import Path
from urllib import error, request
from ..gpu_stage import GpuStageError
from ..registry import MODELS, resolve_model
from ..schemas import GenerationRequest, Purpose
from .llama_cpp import _server_binary, _observed_vram, _parse_chat_completion_response
from .llama_cpp_profiles import load_profile, verify_local_weights, build_llama_server_command

CANDIDATES = {
    "ornith_1_5_35b_a3b_q8": {
        "profile": Path("/app/model-profiles/ornith_q8.json"),
        "weights": Path("/weights/ornith-q8/Ornith-1.5-35B-Q8_0.gguf"),
        "jinja": False,
        "disable_thinking": False,
    },
    "nanbeige4_3_33b_q8": {
        "profile": Path("/app/model-profiles/nanbeige_q8.json"),
        "weights": Path("/weights/nanbeige-q8/Nanbeige4.3-33B-q8_0.gguf"),
        "jinja": True,
        "disable_thinking": True,
        "auto_fit": True,  # L40S-aware layer placement; no arbitrary context cap.
    },
}
LOCAL_ENDPOINT = "http://127.0.0.1:38173"


def infer_q8(payload: dict, *, model_id: str) -> tuple[dict, dict]:
    """Single bounded request, fail closed; no prompt or provider error logging."""
    stage = "GPU_STAGE_PAYLOAD_INVALID"
    process = None
    try:
        candidate = CANDIDATES[model_id]
        data = GenerationRequest.model_validate(payload)
        if (
            resolve_model(data.model, allowed_optional_id=model_id).model_id != model_id
            or data.purpose != Purpose.general_chat
            or data.response_format.type != "text"
        ):
            raise ValueError("Unqualified Q8 request")
        stage = "GPU_STAGE_WEIGHTS_VERIFY"
        profile = load_profile(candidate["profile"])
        model = MODELS[model_id]
        weights_path = candidate["weights"]
        if (
            profile.model_id != model_id
            or profile.source_repo != model.checkpoint
            or profile.source_revision != model.revision
            or profile.quantization != model.quantization
            or profile.quantization != "Q8_0"
            or profile.filename != weights_path.name
        ):
            raise ValueError("Pinned Q8 profile does not match registry")
        verify_local_weights(profile, weights_path)
        stage = "GPU_STAGE_SERVER_BINARY"
        command = build_llama_server_command(
            profile, binary=_server_binary(), weights_path=weights_path,
            context_size=0,
            gpu_layers=("auto" if candidate.get("auto_fit") else 99), threads=4,
            batch_size=128, ubatch_size=128,
        )
        if candidate["jinja"]:
            command.append("--jinja")
        if candidate.get("auto_fit"):
            command.extend(["--fit", "on"])
        stage = "GPU_STAGE_SERVER_START"
        began = time.monotonic()
        process = subprocess.Popen(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        stage = "GPU_STAGE_SERVER_READY"
        for _ in range(130):
            if process.poll() is not None:
                raise RuntimeError("llama-server exited before readiness")
            try:
                with request.urlopen(LOCAL_ENDPOINT + "/health", timeout=2) as response:
                    if response.status == 200:
                        break
            except (error.URLError, TimeoutError):
                pass
            time.sleep(2)
        else:
            raise RuntimeError("llama-server readiness timeout")
        stage = "GPU_STAGE_INFERENCE_HTTP"
        cfg = data.generation_config
        body = {
            "messages": [
                {"role": msg.role, "content": msg.content} for msg in data.messages
            ],
            "temperature": float(cfg.temperature),
            "top_p": float(cfg.top_p),
            "max_tokens": cfg.max_output_tokens,
            "stop": cfg.stop,
            "stream": False,
        }
        if candidate["disable_thinking"]:
            body["chat_template_kwargs"] = {"enable_thinking": False}
        call = request.Request(
            LOCAL_ENDPOINT + "/v1/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with request.urlopen(call, timeout=86400) as response:
            raw = response.read(-1)
        stage = "GPU_STAGE_RESPONSE_PARSE"
        result, input_tokens, output_tokens = _parse_chat_completion_response(raw)
        result["model"] = model_id
        stage = "GPU_STAGE_GPU_METRICS"
        return result, {
            "mock": False, "backend": "llama.cpp", "gpu": "L40S",
            "quantization": "Q8_0",
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "observed_gpu_memory_mib": _observed_vram(),
            "worker_elapsed_seconds": round(time.monotonic() - began, 3),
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
