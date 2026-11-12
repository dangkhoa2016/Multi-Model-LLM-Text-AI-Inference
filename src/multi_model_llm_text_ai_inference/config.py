"""Fail-closed runtime configuration. No implicit GPU mode."""
from __future__ import annotations

import json
import hashlib
import os
import re
import ipaddress
from dataclasses import dataclass

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def require_postgresql_database_url(raw: str | None) -> str:
    """Validate a production DB URL before opening an engine, without logging secrets.

    Offline create_api/llm-text-gateway continue to accept SQLite. Only the
    production ASGI entrypoint and remote CPU worker require PostgreSQL.
    """
    from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import ArgumentError

    error = "Production requires explicit LLM_TEXT_DATABASE_URL with postgresql+psycopg and a database"
    if not isinstance(raw, str) or not raw or raw != raw.strip():
        raise ValueError(error)
    try:
        parsed = make_url(raw)
        if parsed.drivername != "postgresql+psycopg" or not parsed.database:
            raise ValueError(error)

        authority_port = parsed.port
        if authority_port is not None and not 1 <= authority_port <= 65535:
            raise ValueError(error)
        if "port" in parsed.query and not parsed.query["port"]:
            raise ValueError(error)

        # Validate explicit values before dialect serialization: some releases
        # turn numeric zero into an empty default-port entry. Use public URL
        # and dialect APIs so earlier supported SQLAlchemy 2.0 releases work.
        raw_ports = list(parsed.normalized_query.get("port", ()))
        for host_group in parsed.normalized_query.get("host", ()):
            for host in host_group.split(","):
                if host.startswith(("/", "@")):
                    continue  # Unix socket paths may contain literal colons.
                try:
                    ipaddress.ip_address(host.strip("[]"))
                except ValueError:
                    if ":" in host:
                        raw_ports.append(host.rsplit(":", 1)[1])
        if any(
            not value.isascii() or not value.isdecimal() or not 1 <= int(value) <= 65535
            for group in raw_ports for value in group.split(",") if value != ""
        ):
            raise ValueError(error)

        _, parameters = PGDialect_psycopg().create_connect_args(parsed)
        effective_port = parameters.get("port")
        if effective_port is not None:
            values = effective_port.split(",") if isinstance(effective_port, str) else [effective_port]
            # Empty per-host entries select libpq's default port.
            if not values or any(
                isinstance(value, bool) or not str(value).isascii()
                or not str(value).isdecimal() or not 1 <= int(value) <= 65535
                for value in values if value != ""
            ):
                raise ValueError(error)
    except (ArgumentError, ValueError, TypeError, OverflowError):
        raise ValueError(error) from None
    return raw


@dataclass(frozen=True)
class Settings:
    mode: str = "mock"
    database_url: str = "sqlite+pysqlite:///:memory:"
    owner_token: str = ""
    client_key_hashes: dict[str, tuple[str, ...]] | None = None
    max_request_bytes: int = 0
    max_outstanding_jobs_per_client: int = 20
    max_jobs_per_minute_per_client: int = 10
    max_jobs_per_day_per_client: int = 100
    max_model_runs_per_day_per_client: int = 200
    # Legacy setting retained for existing deployments; no GPU admission cap.
    max_gpu_global_daily_reservations: int = 0
    max_job_polls_per_minute_per_client: int = 120
    max_pending_runs_per_model: int = 20
    max_retry_attempts: int = 2
    retention_days: int = 90
    max_requests_per_minute_per_peer: int = 120
    max_requests_per_minute_per_process: int = 2000
    # Application-level forwarding is opt-in; disable Uvicorn proxy-header rewriting.
    trusted_proxy_cidrs: tuple[str, ...] = ()
    max_inflight_requests: int = 64
    max_inflight_requests_per_peer: int = 16
    request_body_timeout_seconds: float = 30.0
    postgres_pool_size: int = 5
    postgres_max_overflow: int = 5
    postgres_pool_timeout_seconds: int = 5
    postgres_statement_timeout_ms: int = 30000
    postgres_lock_timeout_ms: int = 5000
    access_audit_enabled: bool = False
    max_audit_events_per_minute: int = 120
    gpu_ornith_enabled: bool = False
    gpu_nanbeige_enabled: bool = False
    gpu_worker_environment: str | None = None

    def __post_init__(self) -> None:
        if self.mode not in {"mock", "modal-cpu-mock", "modal-gpu-ornith", "modal-gpu-nanbeige", "modal-gpu-qwen", "modal-gpu-muse", "modal-gpu-ornith-q8", "modal-gpu-nanbeige-q8"}:
            raise ValueError("Unsupported inference dispatch mode")
        if not isinstance(self.gpu_ornith_enabled, bool) or not isinstance(self.gpu_nanbeige_enabled, bool):
            raise ValueError("GPU opt-in must be boolean")
        if self.mode == "modal-gpu-ornith" and not self.gpu_ornith_enabled:
            raise ValueError("GPU mode needs explicit LLM_TEXT_GPU_ORNITH_ENABLED=1")
        if self.mode == "modal-gpu-nanbeige" and not self.gpu_nanbeige_enabled:
            raise ValueError("Nanbeige GPU mode needs explicit LLM_TEXT_GPU_NANBEIGE_ENABLED=1")
        # Legacy quota fields are accepted for existing environments but ignored.
        # No application-level rate, daily, pending, or concurrency admission caps.
        if type(self.retention_days) is not int or not 1 <= self.retention_days <= 100000:
            raise ValueError("Invalid retention setting")
        if self.mode.startswith("modal-gpu-"):
            environment = self.gpu_worker_environment
            if not isinstance(environment, str) or not environment or environment != environment.strip():
                raise ValueError("Private GPU mode requires LLM_TEXT_GPU_WORKER_ENVIRONMENT")
        if not 10 <= self.max_requests_per_minute_per_peer <= 10000:
            raise ValueError("Invalid per-peer pre-auth request limit")
        if not 10 <= self.max_requests_per_minute_per_process <= 100000:
            raise ValueError("Invalid per-process pre-auth request limit")
        if not isinstance(self.trusted_proxy_cidrs, tuple):
            raise ValueError("Trusted proxy CIDRs must be a tuple")
        for network in self.trusted_proxy_cidrs:
            try:
                parsed = ipaddress.ip_network(network, strict=True)
            except (ValueError, TypeError) as exc:
                raise ValueError("Invalid trusted proxy CIDR") from exc
            if parsed.prefixlen == 0:
                raise ValueError("Trusting the entire Internet as a proxy is forbidden")
        if not isinstance(self.max_inflight_requests, int) or not 1 <= self.max_inflight_requests <= 4096:
            raise ValueError("Invalid process in-flight request limit")
        if not isinstance(self.max_inflight_requests_per_peer, int) or not (
            1 <= self.max_inflight_requests_per_peer <= self.max_inflight_requests
        ):
            raise ValueError("Invalid per-peer in-flight request limit")
        if not isinstance(self.request_body_timeout_seconds, (int, float)) or not (
            0.01 <= self.request_body_timeout_seconds <= 120
        ):
            raise ValueError("Invalid request body timeout")
        if not isinstance(self.postgres_pool_size, int) or not 1 <= self.postgres_pool_size <= 100:
            raise ValueError("Invalid PostgreSQL pool size")
        if not isinstance(self.postgres_max_overflow, int) or not 0 <= self.postgres_max_overflow <= 100:
            raise ValueError("Invalid PostgreSQL pool overflow")
        if not isinstance(self.postgres_pool_timeout_seconds, int) or not 1 <= self.postgres_pool_timeout_seconds <= 120:
            raise ValueError("Invalid PostgreSQL pool timeout")
        if not isinstance(self.postgres_statement_timeout_ms, int) or not (
            100 <= self.postgres_statement_timeout_ms <= 300000
        ):
            raise ValueError("Invalid PostgreSQL statement timeout")
        if not isinstance(self.postgres_lock_timeout_ms, int) or not (
            1 <= self.postgres_lock_timeout_ms < self.postgres_statement_timeout_ms
        ):
            raise ValueError("Invalid PostgreSQL lock timeout")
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
        gpu_switch = os.getenv("LLM_TEXT_GPU_ORNITH_ENABLED", "0")
        nanbeige_switch = os.getenv("LLM_TEXT_GPU_NANBEIGE_ENABLED", "0")
        if gpu_switch not in {"0", "1"} or nanbeige_switch not in {"0", "1"}:
            raise ValueError("GPU opt-in must be 0 or 1")
        audit_switch = os.getenv("LLM_TEXT_ACCESS_AUDIT_ENABLED", "0")
        if audit_switch not in {"0", "1"}:
            raise ValueError("LLM_TEXT_ACCESS_AUDIT_ENABLED must be 0 or 1")
        return cls(
            mode=os.getenv("LLM_TEXT_MODE", "mock"),
            database_url=os.getenv("LLM_TEXT_DATABASE_URL", "sqlite:///./llm_text_local.sqlite3"),
            owner_token=os.getenv("LLM_TEXT_OWNER_TOKEN", ""),
            client_key_hashes={key: tuple(v) for key, v in raw.items()},
            max_request_bytes=int(os.getenv("LLM_TEXT_MAX_REQUEST_BYTES", "0")),
            max_outstanding_jobs_per_client=int(os.getenv("LLM_TEXT_MAX_OUTSTANDING_JOBS_PER_CLIENT", "20")),
            max_jobs_per_minute_per_client=int(os.getenv("LLM_TEXT_MAX_JOBS_PER_MINUTE_PER_CLIENT", "10")),
            max_jobs_per_day_per_client=int(os.getenv("LLM_TEXT_MAX_JOBS_PER_DAY_PER_CLIENT", "100")),
            max_model_runs_per_day_per_client=int(os.getenv("LLM_TEXT_MAX_MODEL_RUNS_PER_DAY_PER_CLIENT", "200")),
            max_gpu_global_daily_reservations=int(os.getenv("LLM_TEXT_GPU_GLOBAL_DAILY_RESERVATIONS_LIMIT", "0")),
            max_job_polls_per_minute_per_client=int(os.getenv("LLM_TEXT_MAX_JOB_POLLS_PER_MINUTE_PER_CLIENT", "120")),
            max_pending_runs_per_model=int(os.getenv("LLM_TEXT_MAX_PENDING_RUNS_PER_MODEL", "20")),
            max_retry_attempts=int(os.getenv("LLM_TEXT_MAX_RETRY_ATTEMPTS", "2")),
            retention_days=int(os.getenv("LLM_TEXT_RETENTION_DAYS", "90")),
            max_requests_per_minute_per_peer=int(os.getenv("LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER", "120")),
            max_requests_per_minute_per_process=int(os.getenv("LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS", "2000")),
            trusted_proxy_cidrs=tuple(x.strip() for x in
                                      os.getenv("LLM_TEXT_TRUSTED_PROXY_CIDRS", "").split(",") if x.strip()),
            max_inflight_requests=int(os.getenv("LLM_TEXT_MAX_INFLIGHT_REQUESTS", "64")),
            max_inflight_requests_per_peer=int(os.getenv("LLM_TEXT_MAX_INFLIGHT_REQUESTS_PER_PEER", "16")),
            request_body_timeout_seconds=float(os.getenv("LLM_TEXT_REQUEST_BODY_TIMEOUT_SECONDS", "30")),
            postgres_pool_size=int(os.getenv("LLM_TEXT_POSTGRES_POOL_SIZE", "5")),
            postgres_max_overflow=int(os.getenv("LLM_TEXT_POSTGRES_MAX_OVERFLOW", "5")),
            postgres_pool_timeout_seconds=int(os.getenv("LLM_TEXT_POSTGRES_POOL_TIMEOUT_SECONDS", "5")),
            postgres_statement_timeout_ms=int(os.getenv("LLM_TEXT_POSTGRES_STATEMENT_TIMEOUT_MS", "30000")),
            postgres_lock_timeout_ms=int(os.getenv("LLM_TEXT_POSTGRES_LOCK_TIMEOUT_MS", "5000")),
            access_audit_enabled=audit_switch == "1",
            max_audit_events_per_minute=int(os.getenv("LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE", "120")),
            gpu_ornith_enabled=gpu_switch == "1",
            gpu_nanbeige_enabled=nanbeige_switch == "1",
            gpu_worker_environment=os.getenv("LLM_TEXT_GPU_WORKER_ENVIRONMENT"),
        )
