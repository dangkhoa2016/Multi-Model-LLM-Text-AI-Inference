"""Durable job metadata. Raw prompts and API credentials are never persisted."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.pool import StaticPool


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("client_id", "request_id", name="uq_jobs_client_request"),
        UniqueConstraint("client_id", "idempotency_key", name="uq_jobs_client_idempotency"),
        Index("ix_jobs_client_created", "client_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    request_id: Mapped[str] = mapped_column(String(36), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    model_requested: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    prompt_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    config_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    runs: Mapped[list[Run]] = relationship(back_populates="job", cascade="all, delete-orphan")


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        Index("ix_runs_job_id", "job_id"),
        UniqueConstraint("job_id", "model_id", "attempt_count", name="uq_run_model_attempt"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    model_id: Mapped[str] = mapped_column(String(64), nullable=False)
    model_revision: Mapped[str | None] = mapped_column(String(128))
    quantization: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    claim_token: Mapped[str | None] = mapped_column(String(36))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    result_json: Mapped[str | None] = mapped_column(Text)
    metrics_json: Mapped[str | None] = mapped_column(Text)
    config_json: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(64))
    modal_call_id: Mapped[str | None] = mapped_column(String(128))
    dispatch_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    job: Mapped[Job] = relationship(back_populates="runs")


class ClientQuota(Base):
    __tablename__ = "client_quotas"
    client_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModelQuota(Base):
    __tablename__ = "model_quotas"
    model_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UsageWindow(Base):
    __tablename__ = "usage_windows"
    __table_args__ = (
        UniqueConstraint("client_id", "scope", "bucket_start", name="uq_usage_window"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    scope: Mapped[str] = mapped_column(String(64), nullable=False)
    bucket_start: Mapped[int] = mapped_column(Integer, nullable=False)
    used: Mapped[int] = mapped_column(Integer, nullable=False)


def make_engine(url: str):
    kwargs: dict = {"pool_pre_ping": True}
    if url in ("sqlite://", "sqlite+pysqlite:///:memory:"):
        kwargs["connect_args"] = {"check_same_thread": False}
        kwargs["poolclass"] = StaticPool
    elif url.startswith("sqlite:"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


SCHEMA_REVISION = "20261116_0001"


def verify_schema_revision(engine) -> None:
    """Fail closed on partially migrated or externally modified PostgreSQL DBs."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    required = {
        "jobs": {"id", "client_id", "status", "request_id", "fingerprint"},
        "runs": {"id", "job_id", "claim_token", "attempt_count", "config_json",
                 "dispatch_claimed_at", "modal_call_id"},
        "usage_windows": {"client_id", "scope", "bucket_start", "used"},
        "model_quotas": {"model_id"},
        "client_quotas": {"client_id"},
    }
    if any(not inspector.has_table(name) or not columns.issubset({
        column["name"] for column in inspector.get_columns(name)
    }) for name, columns in required.items()):
        raise RuntimeError("PostgreSQL schema missing required tables/columns; run Alembic")
    if not inspector.has_table("alembic_version"):
        raise RuntimeError("PostgreSQL schema is not Alembic-versioned; migrate before startup")
    with engine.connect() as connection:
        versions = connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    if versions != [SCHEMA_REVISION]:
        raise RuntimeError("Unsupported PostgreSQL schema revision; run reviewed Alembic migration")
