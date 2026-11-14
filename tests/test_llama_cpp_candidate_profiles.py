"""Offline candidate-profile regression tests: never call GPU or Modal."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from multi_model_llm_text_ai_inference.engines.llama_cpp_profiles import (
    ArtifactError, ProfileError, build_llama_server_command,
    load_profile, validate_hub_metadata, verify_local_weights,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "models" / "nanbeige_q6k.preflight.json"
SCRIPT = ROOT / "scripts" / "operations" / "nanbeige_cpu_preflight.py"


def test_pinned_nanbeige_profile_is_not_gpu_ready():
    model = load_profile(EXAMPLE)
    assert model.model_id == "nanbeige4_3_33b"
    assert model.source_repo == "CVLTAI/Nanbeige4.3-33B-GGUF"
    assert model.source_revision == "27beacab2a230715a74d1817eb6c1c8e785c06a9"
    assert model.expected_bytes == 27174308576
    assert len(model.expected_sha256) == 64
    assert model.gpu_ready is False


def test_command_is_constructed_not_run_and_only_localhost():
    model = load_profile(EXAMPLE)
    command = build_llama_server_command(model, binary="/app/llama-server",
        weights_path=f"/weights/nanbeige/{model.filename}")
    assert command[0] == "/app/llama-server"
    assert command[command.index("--host") + 1] == "127.0.0.1"
    assert command[command.index("--parallel") + 1] == "1"
    assert command[command.index("-m") + 1].endswith(model.filename)


@pytest.mark.parametrize("params", [
    {"binary": "/bin/bash"}, {"port": 80}, {"context_size": -1},
    {"gpu_layers": -1}, {"threads": 0},
    {"batch_size": 64, "ubatch_size": 128}, {"port": True},
    {"weights_path": "../untrusted.gguf"},
])
def test_command_builder_refuses_unsafe_parameters(params):
    model = load_profile(EXAMPLE)
    options = {"binary": "/app/llama-server",
               "weights_path": f"/weights/{model.filename}"}
    options.update(params)
    with pytest.raises(ProfileError):
        build_llama_server_command(model, **options)


def _make_profile(tmp_path, changes):
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    data.update(changes)
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("changes", [
    {"gpu_validated": True}, {"status": "ready"},
    {"expected_bytes": True}, {"expected_sha256": "a" * 63},
    {"source_revision": "latest"}, {"filename": "../malicious.gguf"},
    {"source_repo": "https://example.org"},
])
def test_profile_fails_closed(tmp_path, changes):
    with pytest.raises(ProfileError):
        load_profile(_make_profile(tmp_path, changes))


def test_profile_rejects_duplicate_json_keys(tmp_path):
    content = EXAMPLE.read_text(encoding="utf-8")
    path = tmp_path / "dup.json"
    path.write_text(content.replace('"gpu_validated": false',
                  '"gpu_validated": false, "gpu_validated": false'), encoding="utf-8")
    with pytest.raises(ProfileError, match="Duplicate"):
        load_profile(path)


def test_weight_file_checked_only_when_explicit(tmp_path):
    model = load_profile(EXAMPLE)
    content = b"synthetic verification fixture\n"
    path = tmp_path / "fixture.gguf"
    path.write_bytes(content)
    fake = replace(model, filename=path.name, expected_bytes=len(content),
                   expected_sha256=hashlib.sha256(content).hexdigest())
    verify_local_weights(fake, path)
    path.write_bytes(content + b"tamper")
    with pytest.raises(ArtifactError, match="SIZE"):
        verify_local_weights(fake, path)
    path.write_bytes(b"z" * len(content))
    with pytest.raises(ArtifactError, match="SHA256"):
        verify_local_weights(fake, path)
    path.unlink()
    with pytest.raises(ArtifactError, match="PATH"):
        verify_local_weights(fake, path)


def test_weight_file_refuses_symlink(tmp_path):
    model = load_profile(EXAMPLE)
    target = tmp_path / "target.gguf"
    target.write_bytes(b"x")
    link = tmp_path / "candidate.gguf"
    link.symlink_to(target)
    with pytest.raises(ArtifactError, match="PATH"):
        verify_local_weights(replace(model, filename=link.name), link)


def test_hub_report_exact_revision_license_size_and_sha():
    model = load_profile(EXAMPLE)
    metadata = {
        "sha": model.source_revision, "private": False, "gated": False,
        "cardData": {"license": model.source_license},
        "siblings": [{"rfilename": model.filename, "size": model.expected_bytes,
                      "lfs": {"sha256": model.expected_sha256}}],
    }
    validate_hub_metadata(model, metadata)
    metadata["siblings"][0]["lfs"]["sha256"] = "a" * 64
    with pytest.raises(ProfileError, match="SHA256"):
        validate_hub_metadata(model, metadata)


def test_cpu_preflight_cli_offline_by_default():
    proc = subprocess.run([sys.executable, "-B", str(SCRIPT)],
        capture_output=True, text=True, check=True, timeout=20)
    data = json.loads(proc.stdout)
    assert data["checks"]["profile"] == "PASS"
    assert data["checks"]["upstream_metadata"] == "NOT_REQUESTED"
    assert data["checks"]["tokenizer_chat_template"] == "NOT_REQUESTED"
    assert data["gpu_ready"] is False
    assert data["gpu_inference_executed"] is False
    assert data["modal_invoked"] is False
    assert data["weights_downloaded"] is False


def test_preview_command_does_not_read_or_download_missing_weights(tmp_path):
    profile = load_profile(EXAMPLE)
    not_downloaded = tmp_path / profile.filename
    proc = subprocess.run([
        sys.executable, "-B", str(SCRIPT),
        "--weights-path", str(not_downloaded), "--preview-command",
    ], capture_output=True, text=True, check=True, timeout=20)
    data = json.loads(proc.stdout)
    assert data["checks"]["local_artifact"] == "NOT_REQUESTED"
    assert data["server_command_preview_not_executed"][0] == "/app/llama-server"
    assert data["gpu_inference_executed"] is False
    assert not not_downloaded.exists()


def test_full_checksum_requires_operator_opt_in(tmp_path):
    profile = load_profile(EXAMPLE)
    not_downloaded = tmp_path / profile.filename
    proc = subprocess.run([
        sys.executable, "-B", str(SCRIPT),
        "--weights-path", str(not_downloaded), "--verify-weights",
    ], capture_output=True, text=True, timeout=20)
    assert proc.returncode == 2
    data = json.loads(proc.stdout)
    assert data["status"] == "PREFLIGHT_FAILED"
    assert data["gpu_inference_executed"] is False
