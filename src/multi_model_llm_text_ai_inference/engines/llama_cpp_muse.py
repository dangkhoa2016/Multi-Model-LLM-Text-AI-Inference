"""Private Muse Glimmer Q8_0 llama.cpp text inference; no public ingress."""
from __future__ import annotations

import atexit
from collections.abc import Callable
from pathlib import Path

from ..gpu_stage import GpuStageError
from ..registry import MODELS, resolve_model
from ..schemas import GenerationRequest, Purpose
from .llama_cpp import _server_binary
from .llama_cpp_q8 import BufferedLlamaRuntime, artifact_guard
from .llama_cpp_profiles import build_llama_server_command, load_profile, verify_local_weights, llama_options

MODEL_ID = "muse_glimmer_30b"
PROFILE_PATH = Path("/app/model-profiles/muse_glimmer_q8.json")
WEIGHTS_PATH = Path("/weights/muse/Muse-Glimmer-30B-Q8_0.gguf")
LOCAL_ENDPOINT = "http://127.0.0.1:38173"


def _prepare() -> tuple[list[str], Callable[[], None]]:
    stage = "GPU_STAGE_WEIGHTS_VERIFY"
    try:
        profile = load_profile(PROFILE_PATH)
        model = MODELS[MODEL_ID]
        if (profile.model_id, profile.source_repo, profile.source_revision,
                profile.quantization, profile.filename) != (
                MODEL_ID, model.checkpoint, model.revision, model.quantization, WEIGHTS_PATH.name):
            raise ValueError("Pinned Muse Q8 profile mismatch")
        guard = artifact_guard(PROFILE_PATH, WEIGHTS_PATH)
        verify_local_weights(profile, WEIGHTS_PATH)
        guard()
        stage = "GPU_STAGE_SERVER_BINARY"
        binary = _server_binary()
        verify = artifact_guard(Path(binary), PROFILE_PATH, WEIGHTS_PATH)
        guard()
        return build_llama_server_command(
            profile, binary=binary, weights_path=WEIGHTS_PATH, **llama_options("MUSE"),
        ) + ["--jinja"], verify
    except GpuStageError:
        raise
    except Exception:
        raise GpuStageError(stage) from None


_RUNTIME = BufferedLlamaRuntime(_prepare)
atexit.register(_RUNTIME.close)


def infer_muse(payload: dict) -> tuple[dict, dict]:
    """One buffered text attempt; reuse only a verified owned server."""
    try:
        data = GenerationRequest.model_validate(payload)
        if (resolve_model(data.model, allowed_optional_id=MODEL_ID).model_id != MODEL_ID
                or data.purpose != Purpose.general_chat or data.response_format.type != "text"):
            raise ValueError("Unqualified request")
    except Exception:
        raise GpuStageError("GPU_STAGE_PAYLOAD_INVALID") from None
    return _RUNTIME.infer(data, MODEL_ID)
