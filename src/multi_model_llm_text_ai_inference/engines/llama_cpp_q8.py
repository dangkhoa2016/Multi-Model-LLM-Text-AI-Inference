"""Private persistent Q8 GGUF adapters."""
from __future__ import annotations
import asyncio
import atexit
import hashlib
import json
import socket
import subprocess
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import NotRequired, TypedDict
from urllib import error, request
from uuid import uuid4

import httpx
from ..gpu_stage import GpuStageError
from ..native_http import NativeHTTP
from ..registry import MODELS, resolve_model
from ..telemetry import llama_slot_metrics
from ..schemas import GenerationRequest, Purpose
from .llama_cpp import _server_binary, _observed_vram, _parse_chat_completion_response, observed_gpu_name
from .llama_cpp_profiles import load_profile, verify_local_weights, build_llama_server_command, llama_options

class Q8Candidate(TypedDict):
    profile: Path
    weights: Path
    jinja: bool
    disable_thinking: bool
    auto_fit: NotRequired[bool]


CANDIDATES: dict[str, Q8Candidate] = {
    "ornith_1_5_35b_a3b": {
        "profile": Path("/app/model-profiles/ornith_q8.json"),
        "weights": Path("/weights/ornith-q8/Ornith-1.5-35B-Q8_0.gguf"),
        "jinja": False,
        "disable_thinking": False,
    },
    "nanbeige4_3_33b": {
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
            **llama_options("NANBEIGE" if candidate.get("auto_fit") else "ORNITH",
                            gpu_layers="auto" if candidate.get("auto_fit") else 99),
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
            "mock": False, "backend": "llama.cpp", "gpu": observed_gpu_name(),
            "quantization": profile.quantization, "model_revision": profile.source_revision,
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


class BufferedLlamaRuntime:
    """Container-local serialized server for the buffered Q8 text routes."""

    def __init__(self, prepare: Callable[[], tuple[list[str], Callable[[], None]]]):
        self._prepare = prepare
        self._lock = Lock()
        self._process: subprocess.Popen | None = None
        self._verify: Callable[[], None] | None = None
        self.load_id: str | None = None
        self.poisoned = False

    def _stop(self) -> None:
        process, self._process = self._process, None
        self._verify = None
        self.load_id = None
        if process is None:
            return
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        except (OSError, subprocess.SubprocessError):
            self.poisoned = True

    def close(self) -> None:
        with self._lock:
            self._stop()

    def _ready(self) -> bool:
        if self._process is None or self._process.poll() is not None:
            return False
        if self._verify is not None:
            self._verify()
        try:
            with request.urlopen(LOCAL_ENDPOINT + "/health", timeout=2) as response:
                return response.status == 200 and self._process.poll() is None
        except (error.URLError, TimeoutError):
            return False

    def infer(self, data: GenerationRequest, model_id: str) -> tuple[dict, dict]:
        with self._lock:
            began = time.monotonic()
            stage = "GPU_STAGE_SERVER_READY"
            try:
                if self.poisoned:
                    raise GpuStageError("GPU_STAGE_SERVER_START")
                reused = self._ready()
                startup = 0.0
                if not reused:
                    self._stop()
                    if self.poisoned:
                        raise GpuStageError("GPU_STAGE_SERVER_START")
                    command, self._verify = self._prepare()
                    stage = "GPU_STAGE_SERVER_START"
                    with socket.socket() as probe:
                        probe.bind(("127.0.0.1", 38173))
                    started = time.monotonic()
                    self._process = subprocess.Popen(
                        command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        stdin=subprocess.DEVNULL,
                    )
                    stage = "GPU_STAGE_SERVER_READY"
                    deadline = started + 260
                    while time.monotonic() < deadline:
                        if self._process.poll() is not None:
                            raise RuntimeError("Owned server exited")
                        if self._ready():
                            break
                        time.sleep(0.25)
                    else:
                        raise RuntimeError("Server readiness timeout")
                    startup = time.monotonic() - started
                    self.load_id = uuid4().hex
                stage = "GPU_STAGE_INFERENCE_HTTP"
                cfg = data.generation_config
                body = {
                    "messages": [{"role": m.role, "content": m.content} for m in data.messages],
                    "temperature": float(cfg.temperature), "top_p": float(cfg.top_p),
                    "max_tokens": cfg.max_output_tokens, "stop": cfg.stop, "stream": False,
                }
                outgoing = request.Request(
                    LOCAL_ENDPOINT + "/v1/chat/completions",
                    data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    method="POST", headers={"Content-Type": "application/json"},
                )
                inference_started = time.monotonic()
                with request.urlopen(outgoing, timeout=86400) as response:
                    raw = response.read(-1)
                inference_elapsed = time.monotonic() - inference_started
                stage = "GPU_STAGE_RESPONSE_PARSE"
                result, input_tokens, output_tokens = _parse_chat_completion_response(raw)
                result["model"] = model_id
                stage = "GPU_STAGE_GPU_METRICS"
                model = MODELS[model_id]
                return result, {
                    "mock": False, "backend": "llama.cpp", "gpu": observed_gpu_name(),
                    "quantization": model.quantization, "model_revision": model.revision,
                    "input_tokens": input_tokens, "output_tokens": output_tokens,
                    "total_tokens": input_tokens + output_tokens,
                    "observed_gpu_memory_mib": _observed_vram(),
                    "worker_elapsed_seconds": round(time.monotonic() - began, 3),
                    "runtime_startup_seconds": round(startup, 3),
                    "inference_http_seconds": round(inference_elapsed, 3),
                    "runtime_load_id": self.load_id, "runtime_reused": reused,
                    **llama_slot_metrics(json.loads(raw).get("timings")),
                }
            except GpuStageError:
                self._stop()
                raise
            except Exception:
                self._stop()
                raise GpuStageError(stage) from None


def artifact_guard(*paths: Path) -> Callable[[], None]:
    def identity(path: Path) -> tuple[int, int, int, int, int]:
        stat = path.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
    original = {path: identity(path) for path in paths}

    def verify() -> None:
        if any(identity(path) != expected for path, expected in original.items()):
            raise GpuStageError("GPU_STAGE_WEIGHTS_VERIFY")
    return verify


def _prepare_ornith() -> tuple[list[str], Callable[[], None]]:
    model_id = "ornith_1_5_35b_a3b"
    candidate = CANDIDATES[model_id]
    stage = "GPU_STAGE_WEIGHTS_VERIFY"
    try:
        profile = load_profile(candidate["profile"])
        model = MODELS[model_id]
        weights = candidate["weights"]
        if (profile.model_id, profile.source_repo, profile.source_revision,
                profile.quantization, profile.filename) != (
                model_id, model.checkpoint, model.revision, model.quantization, weights.name):
            raise ValueError("Pinned profile mismatch")
        guard = artifact_guard(candidate["profile"], weights)
        verify_local_weights(profile, weights)
        guard()
        stage = "GPU_STAGE_SERVER_BINARY"
        binary = _server_binary()
        verify = artifact_guard(Path(binary), candidate["profile"], weights)
        guard()
        return build_llama_server_command(
            profile, binary=binary, weights_path=weights, **llama_options("ORNITH"),
        ), verify
    except GpuStageError:
        raise
    except Exception:
        raise GpuStageError(stage) from None


_ORNITH_RUNTIME = BufferedLlamaRuntime(_prepare_ornith)
atexit.register(_ORNITH_RUNTIME.close)


def infer_ornith_persistent(payload: dict) -> tuple[dict, dict]:
    model_id = "ornith_1_5_35b_a3b"
    try:
        data = GenerationRequest.model_validate(payload)
        if (resolve_model(data.model, allowed_optional_id=model_id).model_id != model_id
                or data.purpose != Purpose.general_chat or data.response_format.type != "text"):
            raise ValueError("Unqualified request")
    except Exception:
        raise GpuStageError("GPU_STAGE_PAYLOAD_INVALID") from None
    return _ORNITH_RUNTIME.infer(data, model_id)


class PersistentLlamaRuntime:
    """Own one loopback llama-server and its transport for a worker container."""

    def __init__(self, command: Callable[[], list[str]], *, port: int = 38173,
                 verify_artifacts: Callable[[], None] | None = None):
        self._command = command
        self._port = port
        self._verify_artifacts = verify_artifacts
        self._process: subprocess.Popen | None = None
        self._transport = NativeHTTP(
            port=port, verify_identity=self._verify_identity,
            deadline_seconds=480.0, read_seconds=60.0,
        )
        self._active = False
        self._closed = False
        self.load_id: str | None = None

    def _verify_identity(self) -> None:
        if self._process is None or self._process.poll() is not None:
            raise RuntimeError("Owned llama-server is unavailable")
        if self._verify_artifacts is not None:
            self._verify_artifacts()

    async def _start(self) -> float:
        command = await asyncio.to_thread(self._command)
        stage = "GPU_STAGE_SERVER_START"
        try:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", self._port))
            started = time.monotonic()
            self._process = subprocess.Popen(
                command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
            stage = "GPU_STAGE_SERVER_READY"
            async with asyncio.timeout(260), httpx.AsyncClient(
                trust_env=False, follow_redirects=False, timeout=2,
            ) as health:
                while True:
                    self._verify_identity()
                    try:
                        response = await health.get(f"http://127.0.0.1:{self._port}/health")
                        if response.status_code == 200:
                            self._verify_identity()
                            break
                    except httpx.TransportError:
                        pass
                    await asyncio.sleep(0.25)
            self.load_id = uuid4().hex
            return time.monotonic() - started
        except Exception:
            raise GpuStageError(stage) from None

    @asynccontextmanager
    async def completion(self, body: dict) -> AsyncIterator[httpx.Response]:
        if self._closed or self._active:
            raise RuntimeError("Persistent runtime unavailable")
        self._active = True
        try:
            reused = self._process is not None
            startup = 0.0 if reused else await self._start()
            async with self._transport.completion(body) as response:
                yield response
            # The transport verified the owned process before and after the
            # request. Never publish lifecycle metrics for a failed context.
            response.extensions["llm_text_runtime_metrics"].update(
                runtime_startup_seconds=round(startup, 3), runtime_reused=reused,
            )
        finally:
            self._active = False

    async def aclose(self) -> None:
        if self._active:
            raise RuntimeError("Persistent runtime is active")
        self._closed = True
        try:
            await self._transport.aclose()
        finally:
            process = self._process
            if process is not None:
                await asyncio.to_thread(self._stop, process)
                self._process = None

    def close_sync(self) -> None:
        """Bounded child-process teardown that needs no event loop or thread.

        Interpreter-exit handlers run after the default executor is shut down,
        so they must not submit work to it. The owning container is already
        shutting down; terminating and reaping the owned child is the only
        cross-process resource that must still be reclaimed synchronously.
        """
        self._closed = True
        process = self._process
        self._process = None
        if process is not None:
            self._stop(process)

    @staticmethod
    def _stop(process: subprocess.Popen) -> None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def nanbeige_runtime() -> PersistentLlamaRuntime:
    model_id = "nanbeige4_3_33b"
    candidate = CANDIDATES[model_id]
    weights = candidate["weights"]
    binary = Path("/app/llama-server")
    identities: dict[Path, tuple[int, int, int, int, int]] = {}

    def identity(path: Path) -> tuple[int, int, int, int, int]:
        stat = path.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns

    def verify_artifacts() -> None:
        if any(identity(path) != verified for path, verified in identities.items()):
            raise RuntimeError("Pinned llama.cpp artifact changed")

    def command() -> list[str]:
        stage = "GPU_STAGE_WEIGHTS_VERIFY"
        try:
            profile = load_profile(candidate["profile"])
            model = MODELS[model_id]
            if (profile.model_id, profile.source_repo, profile.source_revision, profile.quantization) != (
                model_id, model.checkpoint, model.revision, model.quantization,
            ):
                raise ValueError("Q8 profile does not match registry")
            identities[weights] = identity(weights)
            verify_local_weights(profile, weights)
            stage = "GPU_STAGE_SERVER_BINARY"
            identities[binary] = identity(binary)
            with binary.open("rb") as executable:
                digest = hashlib.file_digest(executable, "sha256").hexdigest()
            if digest != "cbd02dd3bbb0ecbb3817a4b5a19aefd9833c74365e4935d4160c3c7cd8fd208f":
                raise ValueError("Pinned llama-server SHA-256 mismatch")
            verify_artifacts()
            return build_llama_server_command(
                profile, binary=str(binary), weights_path=weights,
                **llama_options("NANBEIGE", context_size=16384, gpu_layers="auto"),
            ) + ["--jinja", "--fit", "on"]
        except Exception:
            raise GpuStageError(stage) from None

    return PersistentLlamaRuntime(command, verify_artifacts=verify_artifacts)
