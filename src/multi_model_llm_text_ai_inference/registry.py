"""Metadata only: model presence does not prove runtime compatibility/readiness."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Model:
    model_id: str
    checkpoint: str
    quantization: str
    runtime: str
    context_tokens: int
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
            "max_output_tokens": {"type": "integer", "minimum": 1, "maximum": 2048, "default": 512},
            "stop": {"type": "array", "items": {"type": "string", "maxLength": 100}, "maxItems": 4},
        },
    }


MODELS: dict[str, Model] = {
    "qwen3p8_flash_next": Model("qwen3p8_flash_next", "Qwen3.8-Flash-Next (Strata candidate)", "UD-IQ4_XS", "strata", 8192),
    "ornith_1_5_35b_a3b": Model("ornith_1_5_35b_a3b", "ornith-ai/Ornith-1.5-35B-A3B-GGUF", "Q6_K", "llama.cpp", 8192),
    "nanbeige4_3_33b": Model("nanbeige4_3_33b", "CVLTAI/Nanbeige4.3-33B-GGUF", "Q6_K", "llama.cpp", 8192),
    "muse_glimmer_30b": Model("muse_glimmer_30b", "meta-models/Muse-Glimmer-30B-GGUF", "Q4_K_M", "llama.cpp", 8192, optional=True),
}

# Alias mapping is immutable in process; migration to audited PostgreSQL mapping is separate.
ALIASES: dict[str, str] = {
    "finance_assistant": "ornith_1_5_35b_a3b",
    "query_planner": "ornith_1_5_35b_a3b",
    "report_analyst": "nanbeige4_3_33b",
}


def resolve_model(key: str) -> Model:
    resolved = ALIASES.get(key, key)
    model = MODELS.get(resolved)
    if model is None or model.optional:
        raise KeyError("Unknown or disabled model")
    return model
