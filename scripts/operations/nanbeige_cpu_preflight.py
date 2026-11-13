#!/usr/bin/env python3
"""Candidate GGUF preflight: CPU, read-only, never execute or deploy a model.

Offline by default. Online options fetch *metadata/small tokenizer JSON*, never
checkpoint bytes. No provider token, Modal SDK, DB connection or GPU access.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib import request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

# Standalone CLI bootstraps its local src path before importing the package.
from multi_model_llm_text_ai_inference.engines.llama_cpp_profiles import (  # noqa: E402
    ArtifactError, ProfileError, build_llama_server_command,
    load_profile, validate_hub_metadata, verify_local_weights,
)

DEFAULT_PROFILE = ROOT / "models" / "nanbeige_q6k.preflight.json"
LIMIT = 1_048_576


def _get_json(url: str) -> object:
    req = request.Request(url, headers={"User-Agent": "llm-text-cpu-preflight/1.0"})
    with request.urlopen(req, timeout=20) as response:
        body = response.read(LIMIT + 1)
    if len(body) > LIMIT:
        raise ProfileError("REMOTE_METADATA_OVERSIZE")
    try:
        return json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise ProfileError("REMOTE_METADATA_JSON_INVALID") from None


def _template_report(config: object) -> dict:
    if not isinstance(config, dict):
        raise ProfileError("TOKENIZER_CONFIG_INVALID")
    raw = config.get("chat_template")
    if isinstance(raw, list):
        raw = next((t.get("template") for t in raw if isinstance(t, dict) and t.get("name") == "default"), None)
    if not isinstance(raw, str) or not raw:
        raise ProfileError("CHAT_TEMPLATE_MISSING")
    # Jinja2 is optional and loaded only if explicitly requested.
    from jinja2.sandbox import SandboxedEnvironment
    env = SandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
    env.parse(raw)
    checks: list[dict] = []
    for enabled in (False, True):
        output = env.from_string(raw).render(
            messages=[{"role": "user", "content": "CPU-preflight-synthetic"}],
            tools=[], add_generation_prompt=True, enable_thinking=enabled,
            preserve_thinking=False, tool_call_format="xml",
            bos_token=config.get("bos_token", ""),
            eos_token=config.get("eos_token", ""),
        )
        if "CPU-preflight-synthetic" not in output or "assistant" not in output:
            raise ProfileError("CHAT_TEMPLATE_RENDER_INVALID")
        checks.append({"enable_thinking": enabled, "rendered": True,
                       "output_characters": len(output)})
    return {"syntax_valid": True, "modes": checks}


def inspect(args: argparse.Namespace) -> dict:
    profile = load_profile(args.profile)
    result = {
        "model_id": profile.model_id,
        "source_revision": profile.source_revision,
        "source_license": profile.source_license,
        "artifact_filename": profile.filename,
        "artifact_expected_bytes": profile.expected_bytes,
        "artifact_expected_sha256": profile.expected_sha256,
        "source": "profile_metadata_only",
        "checks": {
            "profile": "PASS",
            "upstream_metadata": "NOT_REQUESTED",
            "tokenizer_chat_template": "NOT_REQUESTED",
            "local_artifact": "NOT_REQUESTED",
        },
        "gpu_ready": False,
        "gpu_inference_executed": False,
        "weights_downloaded": False,
        "modal_invoked": False,
        "database_accessed": False,
        "llama_server_started": False,
    }
    if args.online_metadata:
        info = _get_json(
            "https://huggingface.co/api/models/" + profile.source_repo + "?blobs=true"
        )
        validate_hub_metadata(profile, info)
        result["checks"]["upstream_metadata"] = "PASS_UPSTREAM_REPORTED"
    if args.online_template:
        config = _get_json(
            "https://huggingface.co/" + profile.tokenizer_repo + "/resolve/"
            + profile.tokenizer_revision + "/tokenizer_config.json"
        )
        result["checks"]["tokenizer_chat_template"] = _template_report(config)
    if args.verify_weights:
        if args.weights_path is None:
            raise ProfileError("--verify-weights requires --weights-path")
        verify_local_weights(profile, args.weights_path)
        result["checks"]["local_artifact"] = "PASS_FULL_SHA256"
    if args.preview_command:
        if args.weights_path is None:
            raise ProfileError("Command preview requires an explicit --weights-path")
        result["server_command_preview_not_executed"] = build_llama_server_command(
            profile, binary=args.binary, weights_path=args.weights_path,
            port=args.port, context_size=args.ctx_size,
            gpu_layers=args.gpu_layers, threads=args.threads,
            batch_size=args.batch_size, ubatch_size=args.ubatch_size,
        )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--online-metadata", action="store_true",
                        help="Only fetch Hugging Face model metadata")
    parser.add_argument("--online-template", action="store_true",
                        help="Only fetch pinned tokenizer_config.json and render synthetic Jinja2")
    parser.add_argument("--weights-path", type=Path,
                        help="Explicit local GGUF path; never read unless --verify-weights")
    parser.add_argument("--verify-weights", action="store_true",
                        help="Read and hash the explicitly supplied GGUF file")
    parser.add_argument("--preview-command", action="store_true",
                        help="Construct and display command without executing it")
    parser.add_argument("--binary", default="/app/llama-server")
    parser.add_argument("--port", type=int, default=38173)
    parser.add_argument("--ctx-size", type=int, default=2048)
    parser.add_argument("--gpu-layers", type=int, default=99)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--ubatch-size", type=int, default=128)
    args = parser.parse_args(argv)
    try:
        result = inspect(args)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (ProfileError, ArtifactError) as exc:
        print(json.dumps({"status": "PREFLIGHT_FAILED", "reason": str(exc),
                          "gpu_inference_executed": False, "modal_invoked": False}))
        return 2
    except Exception as exc:
        # Avoid printing third-party URLs, error bodies or request headers.
        print(json.dumps({"status": "PREFLIGHT_UNAVAILABLE",
                          "reason_type": type(exc).__name__,
                          "gpu_inference_executed": False, "modal_invoked": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
