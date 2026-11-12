"""PostgreSQL transaction-scoped quota windows; no Redis dependency.

Callers lock ClientQuota before charging and model rows in deterministic order.
Rejections roll back the transaction, including all window increments.
"""
from __future__ import annotations

from datetime import timedelta
from sqlalchemy import func, select

from .database import Job, UsageWindow, utcnow


class QuotaExceeded(Exception):
    def __init__(self, scope: str, retry_after: int = 60):
        self.scope = scope
        self.retry_after = max(1, retry_after)
        super().__init__(f"Quota exceeded: {scope}")


def consume_window(session, client_id: str, scope: str, *, units: int, limit: int,
                   window_seconds: int) -> None:
    """A client quota row lock must be held for this client's window writes."""
    if limit < 1 or units < 1 or window_seconds < 1:
        raise ValueError("Invalid quota parameters")
    now = int(utcnow().timestamp())
    bucket = now - now % window_seconds
    record = session.scalar(select(UsageWindow).where(
        UsageWindow.client_id == client_id, UsageWindow.scope == scope,
        UsageWindow.bucket_start == bucket,
    ).with_for_update())
    used = record.used if record else 0
    if used + units > limit:
        raise QuotaExceeded(scope, bucket + window_seconds - now)
    if record:
        record.used += units
    else:
        session.add(UsageWindow(client_id=client_id, scope=scope,
                                bucket_start=bucket, used=units))


def pending_jobs(session, client_id: str, limit: int) -> None:
    count = session.scalar(select(func.count()).select_from(Job).where(
        Job.client_id == client_id,
        Job.status.in_(("queued", "dispatching", "running", "dispatch_uncertain",
                        "execution_uncertain", "indeterminate")),
    )) or 0
    if count >= limit:
        raise QuotaExceeded("pending_jobs", 30)


def minute_jobs(session, client_id: str, limit: int) -> None:
    """Preserve rolling minute semantics from the original API."""
    count = session.scalar(select(func.count()).select_from(Job).where(
        Job.client_id == client_id, Job.created_at >= utcnow() - timedelta(minutes=1),
    )) or 0
    if count >= limit:
        raise QuotaExceeded("jobs_per_minute", 60)
