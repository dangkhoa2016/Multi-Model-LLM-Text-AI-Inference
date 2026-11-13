"""CPU-only, model-agnostic llama.cpp artifact profiles.

This module NEVER starts llama-server, downloads weights, calls Modal or writes
to a database. Existing accepted Ornith GPU behavior is deliberately
untouched. A profile is metadata, not proof that a model is GPU-ready.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

_SHA40 = re.compile(r"[0-9a-f]{40}\Z")
_SHA64 = re.compile(r"[0-9a-f]{64}\Z")
_MODEL = re.compile(r"[a-z0-9_]{3,64}\Z")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
_FILE = re.compile(r"[A-Za-z0-9_.-]+\.gguf\Z")
_FIELDS = frozenset({
    "schema_version", "model_id", "source_repo", "source_revision",
    "source_license", "filename", "expected_bytes", "expected_sha256",
    "quantization", "tokenizer_repo", "tokenizer_revision", "status",
    "gpu_validated",
})


class ProfileError(ValueError):
    """Invalid/untrusted profile metadata, without disclosing source content."""


class ArtifactError(ValueError):
    """Artifact absent or mismatched; no partial file is trusted."""


@dataclass(frozen=True, slots=True)
class LlamaCppProfile:
    model_id: str
    source_repo: str
    source_revision: str
    source_license: str
    filename: str
    expected_bytes: int
    expected_sha256: str
    quantization: str
    tokenizer_repo: str
    tokenizer_revision: str

    @property
    def gpu_ready(self) -> bool:
        # A metadata-only candidate must not advertise readiness.
        return False


def _no_duplicates(items: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in items:
        if key in value:
            raise ProfileError("Duplicate JSON profile field")
        value[key] = item
    return value


def load_profile(path: str | Path) -> LlamaCppProfile:
    path = Path(path)
    if not path.is_file() or path.stat().st_size > 32768:
        raise ProfileError("Missing or oversized candidate profile")
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    except (UnicodeError, json.JSONDecodeError):
        raise ProfileError("Profile is not valid UTF-8 JSON") from None
    if not isinstance(data, dict) or set(data) != _FIELDS:
        raise ProfileError("Unexpected or missing candidate profile fields")
    if data["schema_version"] != "llama_cpp_candidate_profile_v1":
        raise ProfileError("Unsupported profile schema")
    if data["status"] != "metadata_only" or data["gpu_validated"] is not False:
        raise ProfileError("Candidate may not claim GPU validation")
    for field, pattern in (
        ("model_id", _MODEL), ("source_repo", _REPO),
        ("source_revision", _SHA40), ("expected_sha256", _SHA64),
        ("filename", _FILE), ("tokenizer_repo", _REPO),
        ("tokenizer_revision", _SHA40),
    ):
        value = data[field]
        if not isinstance(value, str) or not pattern.fullmatch(value):
            raise ProfileError(f"Invalid {field}")
    if data["filename"] in {".gguf", "..gguf"} or ".." in data["filename"]:
        raise ProfileError("Unsafe artifact filename")
    if not isinstance(data["source_license"], str) or not re.fullmatch(
        r"[A-Za-z0-9.+-]{2,64}", data["source_license"]
    ):
        raise ProfileError("Invalid license declaration")
    if not isinstance(data["quantization"], str) or not re.fullmatch(
        r"[A-Za-z0-9_]{2,32}", data["quantization"]
    ):
        raise ProfileError("Invalid quantization")
    if type(data["expected_bytes"]) is not int or not 1 <= data["expected_bytes"] <= 200_000_000_000:
        raise ProfileError("Invalid expected artifact size")
    return LlamaCppProfile(**{key: data[key] for key in (
        "model_id", "source_repo", "source_revision", "source_license",
        "filename", "expected_bytes", "expected_sha256", "quantization",
        "tokenizer_repo", "tokenizer_revision",
    )})


def verify_local_weights(profile: LlamaCppProfile, weights_path: str | Path) -> None:
    """Stream a complete file checksum; only an explicit operator path is read."""
    path = Path(weights_path)
    if path.is_symlink() or not path.is_file() or path.name != profile.filename:
        raise ArtifactError("ARTIFACT_PATH_INVALID")
    if path.stat().st_size != profile.expected_bytes:
        raise ArtifactError("ARTIFACT_SIZE_MISMATCH")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != profile.expected_sha256:
        raise ArtifactError("ARTIFACT_SHA256_MISMATCH")


def validate_hub_metadata(profile: LlamaCppProfile, metadata: object) -> None:
    """Check upstream-reported revision, license, file size and LFS SHA-256.

    Metadata confirmation is NOT the same as verifying downloaded bytes.
    """
    if not isinstance(metadata, dict):
        raise ProfileError("HUB_METADATA_INVALID")
    if metadata.get("sha") != profile.source_revision:
        raise ProfileError("HUB_REVISION_MISMATCH")
    if metadata.get("private") is not False or metadata.get("gated") not in {False, "false"}:
        raise ProfileError("HUB_ACCESS_NOT_PUBLIC")
    card = metadata.get("cardData")
    if not isinstance(card, dict) or card.get("license") != profile.source_license:
        raise ProfileError("HUB_LICENSE_MISMATCH")
    siblings = metadata.get("siblings")
    if not isinstance(siblings, list):
        raise ProfileError("HUB_ARTIFACT_NOT_FOUND")
    matched = [s for s in siblings if isinstance(s, dict) and s.get("rfilename") == profile.filename]
    if len(matched) != 1:
        raise ProfileError("HUB_ARTIFACT_NOT_FOUND")
    entry = matched[0]
    lfs = entry.get("lfs")
    if type(entry.get("size")) is not int or entry["size"] != profile.expected_bytes:
        raise ProfileError("HUB_ARTIFACT_SIZE_MISMATCH")
    if not isinstance(lfs, dict) or lfs.get("sha256") != profile.expected_sha256:
        raise ProfileError("HUB_ARTIFACT_SHA256_MISMATCH")


class LlamaOptions(TypedDict):
    context_size: int
    gpu_layers: int | str
    threads: int
    batch_size: int
    ubatch_size: int


def llama_options(component: str, *, context_size: int = 0,
                  gpu_layers: int | str = 99, threads: int = 4,
                  batch_size: int = 128, ubatch_size: int = 128) -> LlamaOptions:
    import os

    prefix = "LLM_TEXT_" + component + "_"
    try:
        layers = os.getenv(prefix + "GPU_LAYERS", str(gpu_layers))
        options: LlamaOptions = {
            "context_size": int(os.getenv(prefix + "CONTEXT_SIZE", str(context_size))),
            "gpu_layers": "auto" if layers == "auto" else int(layers),
            "threads": int(os.getenv(prefix + "THREADS", str(threads))),
            "batch_size": int(os.getenv(prefix + "BATCH_SIZE", str(batch_size))),
            "ubatch_size": int(os.getenv(prefix + "UBATCH_SIZE", str(ubatch_size))),
        }
    except ValueError:
        raise ProfileError("Invalid llama.cpp runtime configuration") from None
    context = options["context_size"]
    layers = options["gpu_layers"]
    if (context < 0 or (component == "NANBEIGE" and context_size == 16384 and not 1 <= context <= 16384)
            or (layers != "auto" and (not isinstance(layers, int) or not 0 <= layers <= 999))
            or not 1 <= options["threads"] <= 128
            or not 1 <= options["ubatch_size"] <= options["batch_size"] <= 4096):
        raise ProfileError("Invalid llama.cpp runtime configuration")
    return options


def build_llama_server_command(
    profile: LlamaCppProfile,
    *,
    binary: str,
    weights_path: str | Path,
    port: int = 38173,
    context_size: int = 0,
    gpu_layers: int | str = 99,
    threads: int = 4,
    batch_size: int = 128,
    ubatch_size: int = 128,
) -> list[str]:
    """Build but NEVER execute a localhost-only command for a future trial."""
    if not isinstance(binary, str) or Path(binary).name != "llama-server":
        raise ProfileError("Only the llama-server executable is allowed")
    path = Path(weights_path)
    if path.name != profile.filename or ".." in path.parts:
        raise ProfileError("Weight path does not match the pinned filename")
    for name, value, lower, upper in (
        ("port", port, 1024, 65535),
        ("threads", threads, 1, 128),
        ("batch_size", batch_size, 1, 4096),
        ("ubatch_size", ubatch_size, 1, 4096),
    ):
        if type(value) is not int or not lower <= value <= upper:
            raise ProfileError(f"Invalid {name}")
    # Auto-fit allows the GPU runtime to adjust offloaded layers to memory.
    if gpu_layers != "auto" and (type(gpu_layers) is not int or not 0 <= gpu_layers <= 999):
        raise ProfileError("Invalid gpu_layers")
    # llama.cpp interprets 0 as the model's context length.
    if type(context_size) is not int or context_size < 0:
        raise ProfileError("Invalid context_size")
    if ubatch_size > batch_size:
        raise ProfileError("ubatch_size cannot exceed batch_size")
    return [
        binary, "-m", str(path),
        "--host", "127.0.0.1", "--port", str(port),
        "--ctx-size", str(context_size),
        "--n-gpu-layers", str(gpu_layers),
        "--parallel", "1", "--threads", str(threads),
        "--batch-size", str(batch_size), "--ubatch-size", str(ubatch_size),
    ]
