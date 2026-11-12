"""Private Strata/Qwen GPU adapter; import is CPU-safe and never starts a model."""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
from pathlib import Path
from urllib import error, request

from ..gpu_stage import GpuStageError
from ..registry import MODELS, resolve_model
from ..schemas import GenerationRequest, Purpose
from .llama_cpp import _observed_vram, _parse_chat_completion_response

MODEL_ID = "qwen3p8_flash_next"
REVISION = "f5d175de2cf7f720d45d6064019a81fcf056e986"
MODEL_SELECTOR = "UD-IQ4_XS-v31"  # Strata v3.1 identifies the four-shard Unsloth set
WEIGHTS_ROOT = Path("/weights") / REVISION / "UD-IQ4_XS"
LOCAL_ENDPOINT = "http://127.0.0.1:8080"
DATA_DIR = "/tmp/strata-qwen-gateway"
SHARDS = (
    (10946618, "93ff23a08e5cd7501f24fa16f5b415d5807d0175e04edd3ed6a7a41b601a4eef"),
    (49604491008, "13d5dc8b93d039e4cfade5a9af7037f10c97f7ec4e53f75bd2e9ae34aae54aeb"),
    (15256783680, "f6b9b5934908a2043732269dd740155d0f921d0763a1dcdd3452246311651f87"),
    (28800138432, "5de8b5dbf89409acc39468decafd4a4a95b13c29d88a14b0356107897829ec36"),
)


def verify_verified_weights(root: Path = WEIGHTS_ROOT) -> None:
    """Check pinned manifest/size; full SHA-256 was verified during CPU acquisition."""
    try:
        manifest = json.loads((root / "verified-manifest.json").read_text())
        model = MODELS[MODEL_ID]
        if (manifest.get("repo") != model.checkpoint
                or manifest.get("revision") != model.revision
                or len(manifest.get("shards", [])) != 4):
            raise ValueError("manifest identity")
        for i, (size, sha) in enumerate(SHARDS, 1):
            name = f"Qwen3.8-Flash-Next-UD-IQ4_XS-{i:05d}-of-00004.gguf"
            path = root / name
            meta = manifest["shards"][i - 1]
            if (not path.is_file() or path.stat().st_size != size
                    or meta.get("name") != name or meta.get("bytes") != size
                    or meta.get("sha256") != sha):
                raise ValueError("shard identity")
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise GpuStageError("GPU_STAGE_WEIGHTS_VERIFY") from None


def _json_http(path: str, api_key: str, *, payload: dict | None = None,
               timeout: float = 3.0) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    req = request.Request(
        LOCAL_ENDPOINT + path, data=body,
        headers={"Authorization": "Bearer " + api_key,
                 "Content-Type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    with request.urlopen(req, timeout=timeout) as response:
        raw = response.read(-1)
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("unexpected provider data")
    return parsed


def infer_qwen(payload: dict) -> tuple[dict, dict]:
    """One model run, at most one HTTP inference, with safe structured errors."""
    stage = "GPU_STAGE_PAYLOAD_INVALID"
    proc = None
    started = time.monotonic()
    try:
        data = GenerationRequest.model_validate(payload)
        cfg = data.generation_config
        if (resolve_model(data.model).model_id != MODEL_ID
                or data.purpose != Purpose.general_chat
                or data.response_format.type != "text"
):
            raise ValueError("invalid staged input")
        stage = "GPU_STAGE_WEIGHTS_VERIFY"
        verify_verified_weights()
        stage = "GPU_STAGE_SERVER_BINARY"
        if subprocess.run(["strata", "launch", "--help"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          timeout=20, check=False).returncode != 0:
            raise RuntimeError("missing Strata executable")
        local_key = secrets.token_hex(24)
        env = dict(os.environ, STRATA_QWEN_LOCAL_API_KEY=local_key)
        command = [
            "strata", "launch", "--family", "unsloth", "--model", MODEL_SELECTOR,
            "--model-path", str(WEIGHTS_ROOT),
            "--parallel", "1", "--vision", "off", "--drafting", "off",
            "--access", "local", "--port", "8080",
            "--api-key-env", "STRATA_QWEN_LOCAL_API_KEY",
            "--data-dir", DATA_DIR, "--yes", "--no-tui",
        ]
        stage = "GPU_STAGE_SERVER_START"
        started = time.monotonic()
        proc = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
        stage = "GPU_STAGE_SERVER_READY"
        models = None
        for _ in range(210):
            code = proc.poll()
            if code is not None and code != 0:
                raise RuntimeError("Strata exited before readiness")
            try:
                candidate = _json_http("/v1/models", local_key, timeout=3)
                if isinstance(candidate.get("data"), list) and candidate["data"]:
                    models = candidate
                    break
            except (error.URLError, TimeoutError, ValueError, OSError):
                pass
            time.sleep(5)
        if models is None:
            raise TimeoutError("Strata startup timeout")
        provider_model = models["data"][0].get("id")
        if provider_model != "qwen3.8-flash-next-unsloth-ud-iq4_xs-v31":
            raise ValueError("unexpected model from provider")
        stage = "GPU_STAGE_INFERENCE_HTTP"
        messages = [{"role": m.role, "content": m.content} for m in data.messages]
        provider_request = {
            "model": provider_model, "messages": messages,
            "temperature": float(cfg.temperature), "top_p": float(cfg.top_p),
            "max_tokens": cfg.max_output_tokens, "stop": cfg.stop, "stream": False,
        }
        # Raw HTTP response is intentionally parsed through shared safe parser.
        encoded = json.dumps(provider_request, ensure_ascii=False).encode()
        call = request.Request(
            LOCAL_ENDPOINT + "/v1/chat/completions", data=encoded,
            method="POST", headers={"Authorization": "Bearer " + local_key,
                                    "Content-Type": "application/json"},
        )
        with request.urlopen(call, timeout=86400) as response:
            raw = response.read(-1)
        stage = "GPU_STAGE_RESPONSE_PARSE"
        result, input_tokens, output_tokens = _parse_chat_completion_response(raw)
        result["model"] = MODEL_ID
        stage = "GPU_STAGE_GPU_METRICS"
        return result, {
            "mock": False, "backend": "strata", "gpu": "L40S",
            "quantization": MODELS[MODEL_ID].quantization,
            "input_tokens": input_tokens, "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "observed_gpu_memory_mib": _observed_vram(),
            "worker_elapsed_seconds": round(time.monotonic() - started, 3),
        }
    except GpuStageError:
        raise
    except Exception:
        raise GpuStageError(stage) from None
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=25)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
            # Strata can detach its engine from the short-lived launcher.
            try:
                subprocess.run(
                    ["strata", "launch", "--stop", "--data-dir", DATA_DIR],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=60, check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass  # Best-effort cleanup must not overwrite GPU run evidence.
