"""Fail-closed runtime configuration. No implicit GPU mode."""
from __future__ import annotations

import json
import hashlib
import os
import re
from dataclasses import dataclass

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class Settings:
    mode: str = "mock"
    database_url: str = "sqlite+pysqlite:///:memory:"
    owner_token: str = ""
    client_key_hashes: dict[str, tuple[str, ...]] | None = None
    max_request_bytes: int = 131072
    max_outstanding_jobs_per_client: int = 20
    max_jobs_per_minute_per_client: int = 10
    max_jobs_per_day_per_client: int = 100
    max_model_runs_per_day_per_client: int = 200
    max_job_polls_per_minute_per_client: int = 120
    max_pending_runs_per_model: int = 20
    max_retry_attempts: int = 2
    retention_days: int = 90
    max_requests_per_minute_per_peer: int = 120
    max_requests_per_minute_per_process: int = 2000
    access_audit_enabled: bool = False
    max_audit_events_per_minute: int = 120

    def __post_init__(self) -> None:
        if self.mode not in {"mock", "modal-cpu-mock"}:
            raise ValueError("Only CPU mock dispatch modes are supported; GPU dispatch is unavailable")
        if not 4096 <= self.max_request_bytes <= 1048576:
            raise ValueError("Request size must be between 4096 and 1048576 bytes")
        if not 1 <= self.max_outstanding_jobs_per_client <= 200:
            raise ValueError("Invalid outstanding job limit")
        if not 1 <= self.max_jobs_per_minute_per_client <= 100:
            raise ValueError("Invalid per-client minute limit")
        for value in (self.max_jobs_per_day_per_client,
                      self.max_model_runs_per_day_per_client,
                      self.max_job_polls_per_minute_per_client,
                      self.max_pending_runs_per_model, self.retention_days):
            if not isinstance(value, int) or not 1 <= value <= 100000:
                raise ValueError("Invalid durable quota or retention setting")
        if not isinstance(self.max_retry_attempts, int) or not 1 <= self.max_retry_attempts <= 5:
            raise ValueError("Invalid retry attempt limit")
        if not 10 <= self.max_requests_per_minute_per_peer <= 10000:
            raise ValueError("Invalid per-peer pre-auth request limit")
        if not 10 <= self.max_requests_per_minute_per_process <= 100000:
            raise ValueError("Invalid per-process pre-auth request limit")
        if not 1 <= self.max_audit_events_per_minute <= 10000:
            raise ValueError("Invalid audit event limit")
        if not isinstance(self.access_audit_enabled, bool):
            raise ValueError("Audit switch must be boolean")
        if self.owner_token and (not 24 <= len(self.owner_token) <= 1024 or not self.owner_token.isascii()
                                 or not self.owner_token.isprintable() or "REPLACE_WITH" in self.owner_token):
            raise ValueError("Owner token must be at least 24 printable ASCII characters")
        if not self.owner_token:
            raise ValueError("Set a private LLM_TEXT_OWNER_TOKEN before startup")
        seen_hashes: set[str] = set()
        owner_digest = hashlib.sha256(self.owner_token.encode("ascii")).hexdigest()
        for client, hashes in (self.client_key_hashes or {}).items():
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", client) or client == "owner":
                raise ValueError("Invalid client identifier")
            if not hashes or any(not isinstance(item, str) or not _SHA256.fullmatch(item) for item in hashes):
                raise ValueError("Client keys must be nonempty SHA-256 hex digests")
            for item in hashes:
                if item == owner_digest or item in seen_hashes:
                    raise ValueError("API token digest must identify exactly one client or owner")
                seen_hashes.add(item)

    @classmethod
    def from_environment(cls) -> Settings:
        raw = json.loads(os.getenv("LLM_TEXT_CLIENT_KEY_HASHES_JSON", "{}"))
        if not isinstance(raw, dict) or not all(isinstance(v, list) for v in raw.values()):
            raise ValueError("Client key hashes must be a JSON object of arrays")
        audit_switch = os.getenv("LLM_TEXT_ACCESS_AUDIT_ENABLED", "0")
        if audit_switch not in {"0", "1"}:
            raise ValueError("LLM_TEXT_ACCESS_AUDIT_ENABLED must be 0 or 1")
        return cls(
            mode=os.getenv("LLM_TEXT_MODE", "mock"),
            database_url=os.getenv("LLM_TEXT_DATABASE_URL", "sqlite:///./llm_text_local.sqlite3"),
            owner_token=os.getenv("LLM_TEXT_OWNER_TOKEN", ""),
            client_key_hashes={key: tuple(v) for key, v in raw.items()},
            max_request_bytes=int(os.getenv("LLM_TEXT_MAX_REQUEST_BYTES", "131072")),
            max_outstanding_jobs_per_client=int(os.getenv("LLM_TEXT_MAX_OUTSTANDING_JOBS_PER_CLIENT", "20")),
            max_jobs_per_minute_per_client=int(os.getenv("LLM_TEXT_MAX_JOBS_PER_MINUTE_PER_CLIENT", "10")),
            max_jobs_per_day_per_client=int(os.getenv("LLM_TEXT_MAX_JOBS_PER_DAY_PER_CLIENT", "100")),
            max_model_runs_per_day_per_client=int(os.getenv("LLM_TEXT_MAX_MODEL_RUNS_PER_DAY_PER_CLIENT", "200")),
            max_job_polls_per_minute_per_client=int(os.getenv("LLM_TEXT_MAX_JOB_POLLS_PER_MINUTE_PER_CLIENT", "120")),
            max_pending_runs_per_model=int(os.getenv("LLM_TEXT_MAX_PENDING_RUNS_PER_MODEL", "20")),
            max_retry_attempts=int(os.getenv("LLM_TEXT_MAX_RETRY_ATTEMPTS", "2")),
            retention_days=int(os.getenv("LLM_TEXT_RETENTION_DAYS", "90")),
            max_requests_per_minute_per_peer=int(os.getenv("LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER", "120")),
            max_requests_per_minute_per_process=int(os.getenv("LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS", "2000")),
            access_audit_enabled=audit_switch == "1",
            max_audit_events_per_minute=int(os.getenv("LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE", "120")),
        )
