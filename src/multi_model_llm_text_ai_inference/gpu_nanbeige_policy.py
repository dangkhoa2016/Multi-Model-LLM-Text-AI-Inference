"""Fail-closed Nanbeige PostgreSQL identity policy (no database connection)."""
from __future__ import annotations

from hashlib import sha256
import re

from sqlalchemy.engine import make_url
from .config import require_postgresql_database_url

# Preserve the exact exclusions for archived Ornith evidence databases.
ORNITH_EVIDENCE_DATABASE_DIGESTS = frozenset({
    "117ce9fb2cff9719565dbeef4cec4009fd0b504e3c2bc71cd22f622a2da1b3a4",
    "c35387fadd772c69e491788f6e7c9651b97a4020442cb34f7db8b55dd9a85a25",
    "2acea88d3ec0f5c3cc568e9a5ced39159e4c4fe1a36031c92373ac7417f44d66",
    "24584e59c653eebf7d4e6b45bc64bd78f22155f784bdfb5b58f8190af1c4ed52",
})
PROTECTED_SYSTEM_DATABASES = frozenset({"postgres", "neondb", "template0", "template1"})
_DB_NAME = re.compile(r"[a-z][a-z0-9_]{2,62}\Z")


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
        or sha256(db.encode()).hexdigest() in ORNITH_EVIDENCE_DATABASE_DIGESTS
        or not parsed.host or not parsed.username or not parsed.password
    ):
        raise ValueError("Private GPU requires an approved private PostgreSQL database")
    if (
        "neon.tech" in parsed.host.lower()
        and parsed.query.get("sslmode") not in {"require", "verify-ca", "verify-full"}
    ):
        raise ValueError("Private GPU access to Neon PostgreSQL requires TLS")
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
