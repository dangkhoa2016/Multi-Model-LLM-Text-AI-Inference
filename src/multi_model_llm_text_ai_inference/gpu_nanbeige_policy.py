"""Fail-closed Nanbeige PostgreSQL identity policy (no database connection)."""
from __future__ import annotations

import ipaddress
import os
import re

from sqlalchemy.engine import make_url
from .config import require_postgresql_database_url

PROTECTED_SYSTEM_DATABASES = frozenset({"postgres", "template0", "template1"})
_DB_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,62}\Z")


def denied_database_names() -> set[str]:
    values = os.getenv("LLM_TEXT_GPU_DENIED_DATABASES", "")
    names = set(values.split(",")) if values else set()
    if any(not _DB_NAME.fullmatch(name) for name in names):
        raise ValueError("Invalid GPU database denylist")
    return names


def _local_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def require_shared_gpu_database_url(url: str | None) -> str:
    """Validate the existing PostgreSQL URL without a second database-name setting."""
    validated = require_postgresql_database_url(url)
    try:
        parsed = make_url(validated)
    except (TypeError, ValueError):
        raise ValueError("Invalid private GPU database URL") from None
    db = parsed.database
    if (
        not isinstance(db, str) or not _DB_NAME.fullmatch(db)
        or db in PROTECTED_SYSTEM_DATABASES
        or db in denied_database_names()
        or not parsed.host or not parsed.username or not parsed.password
        or {"host", "hostaddr", "dbname", "service", "user", "password"} & parsed.query.keys()
    ):
        raise ValueError("Private GPU requires an approved private PostgreSQL database")
    if (
        not _local_host(parsed.host)
        and parsed.query.get("sslmode") not in {"require", "verify-ca", "verify-full"}
    ):
        raise ValueError("Private GPU access to remote PostgreSQL requires TLS")
    return validated


def require_approved_nanbeige_database_url(
    url: str | None, expected_database: str | None,
) -> str:
    """Compatibility helper for callers explicitly verifying a database name."""
    if not isinstance(expected_database, str) or not _DB_NAME.fullmatch(expected_database):
        raise ValueError("Private GPU requires an approved private PostgreSQL database")
    validated = require_shared_gpu_database_url(url)
    if make_url(validated).database != expected_database:
        raise ValueError("Private GPU database identity mismatch")
    return validated


require_isolated_nanbeige_database_url = require_approved_nanbeige_database_url
