"""Metadata only: model presence does not prove runtime compatibility/readiness."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from .config import resource_name


@dataclass(frozen=True)
class Model:
    model_id: str
    checkpoint: str
    quantization: str
    runtime: str
    context_tokens: int | None
    optional: bool = False
    gpu: str = "L40S"
    status: str = "configured"
    revision: str | None = None
    supports_native_json_schema: bool = False

    def public(self) -> dict:
        return {
            "model_id": self.model_id, "quantization": self.quantization,
            "status": self.status, "context_tokens": self.context_tokens,
            "optional": self.optional,
            "capabilities": ["text_generation"],
            "gpu_ready": False,
        }

    def detail(self) -> dict:
        return {
            **self.public(), "checkpoint": self.checkpoint, "runtime": self.runtime,
            "revision": self.revision, "native_json_schema_verified": self.supports_native_json_schema,
            "model_config_schema": model_config_schema(),
        }


def model_config_schema() -> dict:
    return {
        "type": "object", "additionalProperties": False,
        "properties": {
            "temperature": {"type": "number", "minimum": 0, "maximum": 2, "default": 0},
            "top_p": {"type": "number", "exclusiveMinimum": 0, "maximum": 1, "default": 1},
            "max_output_tokens": {"type": "integer", "minimum": 1, "default": 512},
            "stop": {"type": "array", "items": {"type": "string"}},
        },
    }


MODELS: dict[str, Model] = {
    "qwen3p8_flash_next": Model("qwen3p8_flash_next", "unsloth/Qwen3.8-Flash-Next-GGUF", "UD-IQ4_XS", "strata", None, revision="f5d175de2cf7f720d45d6064019a81fcf056e986"),
    "ornith_1_5_35b_a3b": Model("ornith_1_5_35b_a3b", "ornith-ai/Ornith-1.5-35B-A3B-GGUF", "Q8_0", "llama.cpp", None, revision="12393612fd4f730ff5aadc23e9b8f9648aa49ceb"),
    "nanbeige4_3_33b": Model("nanbeige4_3_33b", "CVLTAI/Nanbeige4.3-33B-GGUF", "Q8_0", "llama.cpp", None, revision="27beacab2a230715a74d1817eb6c1c8e785c06a9"),
    "muse_glimmer_30b": Model("muse_glimmer_30b", "ggml-org/Muse-Glimmer-30B-GGUF", "Q8_0", "llama.cpp", None, optional=True, revision="f7904564af4d624372d459825c1eaf23af73677c"),
}

# Alias mapping is immutable in process; migration to audited PostgreSQL mapping is separate.
ALIASES: dict[str, str] = {
    "finance_assistant": "ornith_1_5_35b_a3b",
    "query_planner": "ornith_1_5_35b_a3b",
    "report_analyst": "nanbeige4_3_33b",
}


def resolve_model(key: str, *, allowed_optional_id: str | None = None) -> Model:
    """Optional models stay hidden unless one explicitly selected GPU gateway owns them."""
    resolved = ALIASES.get(key, key)
    model = MODELS.get(resolved)
    if model is None or (model.optional and model.model_id != allowed_optional_id):
        raise KeyError("Unknown or disabled model")
    return model


@dataclass(frozen=True)
class ExecutionRoute:
    model_id: str
    revision: str | None
    quantization: str
    execution_mode: str
    worker_environment: str | None
    worker_app: str | None
    worker_function: str | None

    def durable_identity(self) -> dict[str, str | None]:
        return {name: getattr(self, name) for name in (
            "execution_mode", "worker_environment", "worker_app", "worker_function")}


_GPU_ROUTES = MappingProxyType({
    "qwen3p8_flash_next": ("modal-gpu-qwen", "multi-model-llm-text-qwen", "llm_text_qwen_gpu_worker"),
    "ornith_1_5_35b_a3b": ("modal-gpu-ornith-q8", "multi-model-llm-text-ornith", "llm_text_ornith_gpu_worker"),
    "nanbeige4_3_33b": ("modal-gpu-nanbeige-q8", "multi-model-llm-text-nanbeige", "llm_text_nanbeige_gpu_worker"),
    "muse_glimmer_30b": ("modal-gpu-muse", "multi-model-llm-text-muse", "llm_text_muse_gpu_worker"),
})
PRIMARY_GPU_MODELS = frozenset(_GPU_ROUTES)
LEGACY_GPU_MODELS = MappingProxyType({
    **{route[0]: key for key, route in _GPU_ROUTES.items()},
    "modal-gpu-ornith": "ornith_1_5_35b_a3b",
    "modal-gpu-nanbeige": "nanbeige4_3_33b",
})
CPU_EXECUTION_MODES = frozenset({"mock", "modal-cpu-mock"})


def validate_enabled_models(ids: tuple[str, ...]) -> tuple[str, ...]:
    if (not isinstance(ids, tuple) or not ids
            or any(not isinstance(i, str) or i not in PRIMARY_GPU_MODELS for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Enabled models must be unique canonical primary model IDs")
    return ids


def parse_enabled_models(raw: str | None) -> tuple[str, ...]:
    if not isinstance(raw, str):
        raise ValueError("LLM_TEXT_ENABLED_MODELS is required in modal mode")
    return validate_enabled_models(tuple(raw.split(",")))


def resolve_execution_route(key: str, *, mode: str, enabled_models: tuple[str, ...] = (),
                            worker_environment: str | None = None,
                            gpu_ornith_enabled: bool = False,
                            gpu_nanbeige_enabled: bool = False) -> ExecutionRoute:
    model_id = ALIASES.get(key, key)
    if mode in CPU_EXECUTION_MODES:
        model = resolve_model(key)
        app, function = (None, None) if mode == "mock" else (
            resource_name("GATEWAY_APP_NAME", "multi-model-llm-text-ai-inference"), "llm_text_cpu_mock_job_worker")
        return ExecutionRoute(model.model_id, model.revision, model.quantization,
                              mode, None, app, function)
    if mode == "modal":
        if model_id not in validate_enabled_models(enabled_models):
            raise KeyError("Unknown or disabled model")
    elif LEGACY_GPU_MODELS.get(mode) != model_id:
        raise KeyError("Unknown or disabled model")
    elif mode == "modal-gpu-ornith" and not gpu_ornith_enabled:
        raise ValueError("Ornith requires explicit opt-in")
    elif mode == "modal-gpu-nanbeige" and not gpu_nanbeige_enabled:
        raise ValueError("Nanbeige requires explicit opt-in")
    if (not isinstance(worker_environment, str) or not worker_environment
            or worker_environment != worker_environment.strip() or len(worker_environment) > 128):
        raise ValueError("Private GPU mode requires LLM_TEXT_GPU_WORKER_ENVIRONMENT")
    model = MODELS[model_id]
    execution_mode, app, function = _GPU_ROUTES[model_id]
    component = {"qwen3p8_flash_next": "QWEN", "ornith_1_5_35b_a3b": "ORNITH",
                 "nanbeige4_3_33b": "NANBEIGE", "muse_glimmer_30b": "MUSE"}[model_id]
    app = resource_name(component + "_APP_NAME", app)
    return ExecutionRoute(model_id, model.revision, model.quantization,
                          execution_mode, worker_environment, app, function)
