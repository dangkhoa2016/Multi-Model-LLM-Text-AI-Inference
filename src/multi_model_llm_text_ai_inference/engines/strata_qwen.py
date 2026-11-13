"""Private Strata/Qwen GPU adapter; import is CPU-safe and never starts a model."""
from __future__ import annotations

import atexit
import json
import os
import secrets
import subprocess
import time
from threading import Lock
from pathlib import Path
from urllib import error, request

from ..gpu_stage import GpuStageError
from ..registry import MODELS, resolve_model
from ..telemetry import strata_request_metrics
from ..schemas import GenerationRequest, Purpose
from .llama_cpp import _observed_vram, _parse_chat_completion_response, observed_gpu_name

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


PROVIDER_MODEL = "qwen3.8-flash-next-unsloth-ud-iq4_xs-v31"


class StrataRuntime:
    """One serialized engine per worker process; never replay a submitted request."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.proc: subprocess.Popen | None = None
        self.key = ""
        self.load_id = ""
        self.poisoned = False

    def _stop(self) -> None:
        proc, self.proc = self.proc, None
        self.key = self.load_id = ""
        if proc is None:
            return
        failed = False
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=25)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
        except (OSError, subprocess.SubprocessError):
            failed = True
        try:
            stopped = subprocess.run(
                ["strata", "launch", "--stop", "--data-dir", DATA_DIR],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=60, check=False,
            )
            failed = failed or stopped.returncode != 0
        except (OSError, subprocess.SubprocessError):
            failed = True
        self.poisoned = self.poisoned or failed

    def close(self) -> None:
        with self.lock:
            self._stop()

    def _ready(self) -> bool:
        if self.proc is None or self.proc.poll() not in (None, 0):
            return False
        try:
            models = _json_http("/v1/models", self.key, timeout=3)
        except (error.URLError, TimeoutError, ValueError, OSError):
            return False
        data = models.get("data")
        if not isinstance(data, list) or not data:
            return False
        if not isinstance(data[0], dict) or data[0].get("id") != PROVIDER_MODEL:
            raise GpuStageError("GPU_STAGE_SERVER_READY")
        return True

    def _start(self) -> float:
        if self.poisoned:
            raise GpuStageError("GPU_STAGE_SERVER_START")
        verify_verified_weights()
        try:
            binary = subprocess.run(
                ["strata", "launch", "--help"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=20, check=False,
            )
            if binary.returncode != 0:
                raise RuntimeError("missing Strata executable")
        except (OSError, subprocess.SubprocessError, RuntimeError):
            raise GpuStageError("GPU_STAGE_SERVER_BINARY") from None
        self.key = secrets.token_hex(24)
        command = [
            "strata", "launch", "--family", "unsloth", "--model", MODEL_SELECTOR,
            "--model-path", str(WEIGHTS_ROOT),
            "--parallel", "1", "--vision", "off", "--drafting", "off",
            "--access", "local", "--port", "8080",
            "--api-key-env", "STRATA_QWEN_LOCAL_API_KEY",
            "--data-dir", DATA_DIR, "--yes", "--no-tui",
        ]
        started = time.monotonic()
        try:
            self.proc = subprocess.Popen(
                command, env=dict(os.environ, STRATA_QWEN_LOCAL_API_KEY=self.key),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except (OSError, subprocess.SubprocessError):
            self.poisoned = True
            raise GpuStageError("GPU_STAGE_SERVER_START") from None
        deadline = started + 1050
        while time.monotonic() < deadline:
            if self.proc.poll() not in (None, 0):
                break
            if self._ready():
                self.load_id = secrets.token_hex(16)
                return time.monotonic() - started
            time.sleep(min(1.0, max(0.0, deadline - time.monotonic())))
        raise GpuStageError("GPU_STAGE_SERVER_READY")

    def infer(self, payload: dict) -> tuple[dict, dict]:
        stage = "GPU_STAGE_PAYLOAD_INVALID"
        try:
            data = GenerationRequest.model_validate(payload)
            if (resolve_model(data.model).model_id != MODEL_ID
                    or data.purpose != Purpose.general_chat
                    or data.response_format.type != "text"):
                raise ValueError("invalid staged input")
        except Exception:
            raise GpuStageError(stage) from None
        with self.lock:
            started = time.monotonic()
            try:
                stage = "GPU_STAGE_SERVER_READY"
                reused = self._ready()
                if not reused:
                    self._stop()
                    startup = self._start()
                else:
                    startup = 0.0
                stage = "GPU_STAGE_INFERENCE_HTTP"
                cfg = data.generation_config
                provider_request = {
                    "model": PROVIDER_MODEL,
                    "messages": [{"role": m.role, "content": m.content} for m in data.messages],
                    "temperature": float(cfg.temperature), "top_p": float(cfg.top_p),
                    "max_tokens": cfg.max_output_tokens, "stop": cfg.stop, "stream": False,
                }
                call = request.Request(
                    LOCAL_ENDPOINT + "/v1/chat/completions",
                    data=json.dumps(provider_request, ensure_ascii=False).encode(),
                    method="POST", headers={"Authorization": "Bearer " + self.key,
                                            "Content-Type": "application/json"},
                )
                inference_started = time.monotonic()
                with request.urlopen(call, timeout=86400) as response:
                    raw = response.read(-1)
                inference_elapsed = time.monotonic() - inference_started
                stage = "GPU_STAGE_RESPONSE_PARSE"
                result, input_tokens, output_tokens = _parse_chat_completion_response(raw)
                result["model"] = MODEL_ID
                stage = "GPU_STAGE_GPU_METRICS"
                return result, {
                    "mock": False, "backend": "strata", "gpu": observed_gpu_name(),
                    "quantization": MODELS[MODEL_ID].quantization, "model_revision": REVISION,
                    "input_tokens": input_tokens, "output_tokens": output_tokens,
                    "total_tokens": input_tokens + output_tokens,
                    "observed_gpu_memory_mib": _observed_vram(),
                    "worker_elapsed_seconds": round(time.monotonic() - started, 3),
                    "runtime_startup_seconds": round(startup, 3),
                    "inference_http_seconds": round(inference_elapsed, 3),
                    "runtime_load_id": self.load_id,
                    "runtime_reused": reused,
                    **strata_request_metrics(json.loads(raw).get("timings")),
                }
            except GpuStageError:
                self._stop()
                raise
            except Exception:
                self._stop()
                raise GpuStageError(stage) from None


_RUNTIME = StrataRuntime()
atexit.register(_RUNTIME.close)


def infer_qwen(payload: dict) -> tuple[dict, dict]:
    """Reuse only a healthy, identity-checked local engine; no automatic POST retry."""
    return _RUNTIME.infer(payload)
