#!/usr/bin/env python3
"""Dry-run-first provisioning of NEW Modal Secrets for CPU-only gateway.

--apply is opt-in and requires explicit profile/environment. It never updates
existing secrets, runs migrations, deploys functions or starts GPU instances.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from multi_model_llm_text_ai_inference.config import Settings, require_postgresql_database_url, resource_name
from pathlib import Path as _Path
import importlib.util as _importlib
_spec = _importlib.spec_from_file_location("llm_text_rotation", _Path(__file__).with_name("rotate_api_tokens.py"))
_rotation = _importlib.module_from_spec(_spec)
_spec.loader.exec_module(_rotation)
RotationError = _rotation.RotationError
read_private_file = _rotation.read_private_file

AUTH_KEYS = {"LLM_TEXT_API_BEARER_TOKEN", "LLM_TEXT_CLIENT_KEY_HASHES_JSON", "LLM_TEXT_MODE"}
DATABASE_KEYS = {"LLM_TEXT_DATABASE_URL"}
REDIS_KEYS = {"LLM_TEXT_REDIS_URL"}


class SetupError(Exception):
    pass


def read_env(path: Path) -> dict[str, str]:
    try:
        data, _ = read_private_file(path)
    except RotationError:
        raise SetupError("Cannot read owner-only private environment file") from None
    fields: dict[str, str] = {}
    for raw in data.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in raw:
            raise SetupError("Invalid private environment file")
        key, value = raw.split("=", 1)
        if key not in AUTH_KEYS | DATABASE_KEYS | REDIS_KEYS or key in fields:
            raise SetupError("Unknown or duplicate key in deployment environment file")
        fields[key] = value
    if not AUTH_KEYS.intersection(fields) or not DATABASE_KEYS.issubset(fields):
        raise SetupError("Missing owner authentication or PostgreSQL connection setting")
    try:
        require_postgresql_database_url(fields["LLM_TEXT_DATABASE_URL"])
    except ValueError:
        # Do not reveal the URL or credentials in error text.
        raise SetupError("Invalid PostgreSQL connection URL for Modal CPU deployment") from None
    if fields.get("LLM_TEXT_MODE", "mock") != "mock":
        raise SetupError("Only CPU mock dispatcher is supported")
    try:
        # Parse credentials without mutating the process environment.
        import json
        hashes = json.loads(fields.get("LLM_TEXT_CLIENT_KEY_HASHES_JSON", "{}"))
        if not isinstance(hashes, dict) or any(not isinstance(v, list) for v in hashes.values()):
            raise ValueError("Invalid digest mapping")
        Settings(owner_token=fields["LLM_TEXT_API_BEARER_TOKEN"],
                 client_key_hashes={name: tuple(keys) for name, keys in hashes.items()},
                 redis_url=fields.get("LLM_TEXT_REDIS_URL", ""))
        if "LLM_TEXT_REDIS_URL" in fields and not fields["LLM_TEXT_REDIS_URL"].startswith("rediss://"):
            raise ValueError("Hosted Redis requires TLS")
    except (KeyError, ValueError, TypeError):
        raise SetupError("Authentication configuration is invalid") from None
    return fields


def secret_entries(fields: dict[str, str]) -> list[tuple[str, dict[str, str]]]:
    auth_name = resource_name("AUTH_SECRET_NAME", "multi-model-llm-text-auth")
    database_name = resource_name("DATABASE_SECRET_NAME", "multi-model-llm-text-postgresql")
    redis_name = resource_name("REDIS_SECRET_NAME", "multi-model-llm-text-redis")
    entries = [(database_name, {key: fields[key] for key in DATABASE_KEYS}),
               (auth_name, {key: fields[key] for key in AUTH_KEYS if key in fields})]
    if "LLM_TEXT_REDIS_URL" in fields:
        entries.append((redis_name, {key: fields[key] for key in REDIS_KEYS}))
    names = {name for name, _ in entries}
    if len(names) != len(entries):
        raise SetupError("Duplicate target Secret; refusing to overwrite")
    return entries


def provision(fields: dict[str, str], profile: str, environment: str) -> None:
    entries = secret_entries(fields)
    os.environ["MODAL_PROFILE"] = profile
    os.environ["MODAL_ENVIRONMENT"] = environment
    try:
        import modal
        existing = {secret.name for secret in modal.Secret.objects.list(
            environment_name=environment)}
    except Exception:
        raise SetupError("Cannot inspect the selected Modal environment; no Secret was created") from None
    if {name for name, _ in entries} & existing:
        raise SetupError("Existing target Secret; refusing to overwrite")
    for name, values in entries:
        try:
            modal.Secret.objects.create(name, values, allow_existing=False,
                                        environment_name=environment)
        except Exception:
            raise SetupError("Secret creation outcome uncertain; inspect Modal before retrying") from None
        print(f"New Secret created: {name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--profile")
    parser.add_argument("--environment")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        fields = read_env(args.env_file)
        try:
            secret_entries(fields)
        except ValueError:
            raise SetupError("Invalid deployment resource name") from None
        if not args.apply:
            print("DRY RUN PASS: CPU-only configuration validated offline; no provider contact")
            return 0
        if not args.profile or not args.environment:
            raise SetupError("--apply requires explicit --profile and --environment")
        provision(fields, args.profile, args.environment)
        print("Secrets staged. Migrations and Modal deployment are separate operator actions.")
        return 0
    except SetupError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
