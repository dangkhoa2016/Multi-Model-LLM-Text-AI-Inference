#!/usr/bin/env python3
"""Offline, fail-closed, dry-run-first rotation of an operator-managed .env file.

No deployment, GPU, network, provider Secret, or key material printed to stdout.
Run with --apply only after reviewing a private backup and target environment.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import stat
import tempfile
from pathlib import Path

OWNER_KEY = "LLM_TEXT_OWNER_TOKEN"
CLIENT_KEY = "LLM_TEXT_CLIENT_KEY_HASHES_JSON"
CLIENT_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{24,1024}\Z")


class RotationError(ValueError):
    """Safe, non-secret operator-facing rotation error."""


def read_private_file(path: Path) -> tuple[str, os.stat_result]:
    """Reject public, symlinked, or non-owner files before reading secrets."""
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or (before.st_mode & 0o077):
            raise RotationError("Secret files must be regular files with permissions 0600")
        if hasattr(os, "getuid") and before.st_uid != os.getuid():
            raise RotationError("Secret file must be owned by the invoking user")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags)
        try:
            actual = os.fstat(fd)
            if (actual.st_dev, actual.st_ino) != (before.st_dev, before.st_ino):
                raise RotationError("Secret file changed during validation")
            with os.fdopen(fd, "r", encoding="utf-8") as handle:
                fd = -1
                text = handle.read(65537)
        finally:
            if fd != -1:
                os.close(fd)
        if len(text) > 65536 or "\x00" in text:
            raise RotationError("Secret file is too large or malformed")
        return text, before
    except (FileNotFoundError, IsADirectoryError, PermissionError, UnicodeError, OSError) as exc:
        raise RotationError("Secret file could not be securely read") from exc


def read_token(path: Path) -> str:
    source, _ = read_private_file(path)
    # Accept exactly one printable token line; never echo invalid input back.
    token = source.removesuffix("\n")
    if not TOKEN_RE.fullmatch(token):
        raise RotationError("Token file must contain one 24–1024 character URL-safe token")
    return token


def get_value(lines: list[str], variable: str) -> tuple[int, str]:
    matches = [(index, line[len(variable) + 1:]) for index, line in enumerate(lines)
               if line.startswith(variable + "=")]
    if len(matches) != 1:
        raise RotationError("Expected exactly one target variable in private environment file")
    return matches[0]


def build_change(*, env_content: str, mode: str, step: str,
                 old_token: str, new_token: str, client_id: str | None) -> str:
    if hmac.compare_digest(old_token, new_token):
        raise RotationError("Old and new tokens must differ")
    lines = env_content.splitlines(keepends=True)
    # splitlines(keepends=True) preserves original comments and blank lines.
    # Inspect every existing digest, not just the target account. A staged
    # duplicate would make Settings reject the whole deployment on restart.
    _, owner_value = get_value(lines, OWNER_KEY)
    try:
        _, clients_value = get_value(lines, CLIENT_KEY)
    except RotationError:
        # Named client map is optional on a single-owner deployment.
        if mode != "owner" or any(line.startswith(CLIENT_KEY + "=") for line in lines):
            raise
        clients_value = "{}"
    try:
        all_clients = json.loads(clients_value.rstrip("\r\n"))
        if not isinstance(all_clients, dict):
            raise ValueError("not a client mapping")
        all_hashes = set()
        for client_name, client_digests in all_clients.items():
            if (not CLIENT_ID_RE.fullmatch(client_name) or client_name == "owner"
                    or not isinstance(client_digests, list) or not client_digests):
                raise ValueError("invalid client mapping")
            for candidate in client_digests:
                if (not isinstance(candidate, str) or not re.fullmatch(r"[a-f0-9]{64}", candidate)
                        or candidate in all_hashes):
                    raise ValueError("duplicate or invalid digest")
                all_hashes.add(candidate)
        owner_digest = hashlib.sha256(owner_value.rstrip("\r\n").encode("ascii")).hexdigest()
        if owner_digest in all_hashes:
            raise ValueError("owner digest collision")
    except (ValueError, TypeError, UnicodeError) as exc:
        raise RotationError("Existing owner or client credential configuration is invalid") from None
    next_digest = hashlib.sha256(new_token.encode("ascii")).hexdigest()
    if mode == "owner" and next_digest in all_hashes:
        raise RotationError("New owner token is already assigned to a client")
    if mode == "client" and (next_digest == owner_digest or any(
        next_digest in hashes for name, hashes in all_clients.items() if name != client_id
    )):
        raise RotationError("New client token is already assigned to another identity")
    if mode == "owner":
        if step != "replace" or client_id is not None:
            raise RotationError("Owner rotation supports only --step replace without --client-id")
        position, original = get_value(lines, OWNER_KEY)
        if not hmac.compare_digest(original.rstrip("\r\n"), old_token):
            raise RotationError("Owner token does not match the configured credential")
        lines[position] = f"{OWNER_KEY}={new_token}\n"
    elif mode == "client":
        if step not in {"stage", "finalize"} or not client_id or not CLIENT_ID_RE.fullmatch(client_id):
            raise RotationError("Client rotation requires --client-id and --step stage or finalize")
        if client_id == "owner":
            raise RotationError("Client ID cannot be owner")
        position, original = get_value(lines, CLIENT_KEY)
        try:
            clients = json.loads(original.rstrip("\r\n"))
        except (ValueError, TypeError) as exc:
            raise RotationError("Invalid client hashes JSON in environment file") from exc
        if not isinstance(clients, dict) or not isinstance(clients.get(client_id), list):
            raise RotationError("Client must already exist with a hash list")
        hashes = clients[client_id]
        if not hashes or any(not isinstance(item, str) or not re.fullmatch(r"[a-f0-9]{64}", item)
                             for item in hashes):
            raise RotationError("Existing client hashes are invalid")
        old_hash = hashlib.sha256(old_token.encode("ascii")).hexdigest()
        new_hash = hashlib.sha256(new_token.encode("ascii")).hexdigest()
        if old_hash not in hashes:
            raise RotationError("Old token digest is not assigned to this client")
        if step == "stage":
            if new_hash in hashes:
                raise RotationError("New token already staged; refusing duplicate mutation")
            clients[client_id] = [*hashes, new_hash]
        else:
            if new_hash not in hashes:
                raise RotationError("New token must be staged before finalize")
            clients[client_id] = [item for item in hashes if item != old_hash]
        lines[position] = CLIENT_KEY + "=" + json.dumps(clients, sort_keys=True, separators=(",", ":")) + "\n"
    else:
        raise RotationError("Invalid rotation mode")
    return "".join(lines)


def atomic_replace(path: Path, content: str, original: os.stat_result) -> None:
    # File check prevents accidental overwrite of a concurrently changed config.
    current = path.lstat()
    if (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns) != (
        original.st_dev, original.st_ino, original.st_size, original.st_mtime_ns,
    ):
        raise RotationError("Environment file changed during rotation; refusing to overwrite")
    tmp: str | None = None
    try:
        fd, tmp = tempfile.mkstemp(prefix=".llm-text-token-", dir=str(path.parent))
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        tmp = None
        if hasattr(os, "O_DIRECTORY"):
            directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if tmp is not None:
            os.unlink(tmp)


def main(args: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=("owner", "client"))
    parser.add_argument("--step", required=True, choices=("replace", "stage", "finalize"))
    parser.add_argument("--env-file", required=True, type=Path,
                        help="Private .env file (0600) for the intended deployment")
    parser.add_argument("--old-token-file", required=True, type=Path, help="Private file (0600)")
    parser.add_argument("--new-token-file", required=True, type=Path, help="Private file (0600)")
    parser.add_argument("--client-id", help="Required for client mode")
    parser.add_argument("--apply", action="store_true", help="Write atomically; default is dry-run")
    parsed = parser.parse_args(args)
    try:
        if parsed.env_file == parsed.old_token_file or parsed.env_file == parsed.new_token_file:
            raise RotationError("Environment and token files must be different")
        original_content, original_stat = read_private_file(parsed.env_file)
        old_token = read_token(parsed.old_token_file)
        new_token = read_token(parsed.new_token_file)
        content = build_change(env_content=original_content, mode=parsed.mode, step=parsed.step,
                               old_token=old_token, new_token=new_token, client_id=parsed.client_id)
        if parsed.apply:
            atomic_replace(parsed.env_file, content, original_stat)
            print("APPLIED: offline environment change. Restart/reload gateway and verify protected GET.")
        else:
            print("DRY RUN PASSED: no files changed. Add --apply to write private .env atomically.")
        print("No cloud resources, provider Secrets, Modal workers, or GPUs were accessed.")
        return 0
    except (RotationError, OSError) as exc:
        # All explicit errors are fixed text; never include raw exception/file/token details.
        print(f"ERROR: {str(exc) if isinstance(exc, RotationError) else 'Secure file operation failed'}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
