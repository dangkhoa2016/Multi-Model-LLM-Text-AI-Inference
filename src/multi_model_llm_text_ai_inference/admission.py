"""Safe, bounded admission counters. Global quota serialized by PostgreSQL row locks."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from .database import Job, utcnow


class CapacityExceeded(Exception):
    pass


def admit(session, client_id: str, *, max_outstanding: int, max_minute: int) -> None:
    # Caller must hold the ClientQuota row lock on PostgreSQL.
    pending = session.scalar(select(func.count()).select_from(Job).where(
        Job.client_id == client_id,
        Job.status.in_(["queued", "running", "indeterminate", "cancel_requested"]),
    ))
    if pending is not None and pending >= max_outstanding:
        raise CapacityExceeded("Too many outstanding jobs")
    recent = session.scalar(select(func.count()).select_from(Job).where(
        Job.client_id == client_id,
        Job.created_at >= utcnow() - timedelta(minutes=1),
    ))
    if recent is not None and recent >= max_minute:
        raise CapacityExceeded("Submission rate exceeded")
