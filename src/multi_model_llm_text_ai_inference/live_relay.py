"""Opt-in transient PostgreSQL SSE relay using the existing durable authority.

No new database tables, stored provisional results or external service.
A direct (not transaction-pooled) PostgreSQL connection is required for LISTEN.
Only ciphertext is passed to pg_notify; database administrators remain trusted.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, text

from .database import Job, Run
from .jobs import JobStore

MAX_TEXT_BYTES = 65536
MAX_EVENTS = 65536


@dataclass(frozen=True)
class StreamAddress:
    channel: str
    lock: int

    @classmethod
    def owned(cls, client: str, request_id: str) -> StreamAddress:
        raw = hashlib.sha256(json.dumps(
            ["llm-text-live-v1", client, request_id],
            separators=(",", ":"),
        ).encode()).digest()
        return cls("llm_live_" + raw.hex()[:48], int.from_bytes(raw[:8], "big", signed=True))


def _cipher(token: str) -> Any:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = hashlib.sha256(b"llm-text-live-v1\x00" + token.encode()).digest()
    return AESGCM(key)


def _seal(address: StreamAddress, run_id: str, token: str, seq: int, delta: str) -> str:
    nonce = os.urandom(12)
    body = json.dumps([seq, delta], ensure_ascii=False, separators=(",", ":")).encode()
    aad = (address.channel + ":" + run_id).encode()
    return base64.b64encode(nonce + _cipher(token).encrypt(nonce, body, aad)).decode("ascii")


def open_event(address: StreamAddress, run_id: str, token: str, envelope: str) -> tuple[int, str]:
    if not 1 <= len(envelope) <= 7900:
        raise ValueError("invalid live event size")
    data = base64.b64decode(envelope, validate=True)
    aad = (address.channel + ":" + run_id).encode()
    try:
        seq, delta = json.loads(_cipher(token).decrypt(data[:12], data[12:], aad))
    except Exception:
        raise ValueError("invalid live event") from None
    if type(seq) is not int or not 0 <= seq < MAX_EVENTS or not isinstance(delta, str) or not delta:
        raise ValueError("invalid live event")
    return seq, delta


class LiveListener:
    def __init__(self, connection: Any, address: StreamAddress):
        self.connection = connection
        self.address = address
        self._lock = threading.Lock()
        self._closed = False

    def receive(self) -> list[str]:
        with self._lock:
            if self._closed:
                return []
            return [n.payload for n in self.connection.notifies(timeout=0.2, stop_after=16)
                    if n.channel == self.address.channel]

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self.connection.close()


class PostgresLiveRelay:
    """Explicit dependency for a gateway listener and a fenced worker publisher."""

    def __init__(self, dsn: str):
        if not dsn.startswith(("postgresql://", "postgres://")):
            raise ValueError("direct PostgreSQL DSN required")
        self._dsn = dsn

    @classmethod
    def from_environment(cls) -> PostgresLiveRelay | None:
        dsn = os.getenv("LLM_TEXT_LIVE_POSTGRESQL_DSN")
        if dsn:
            return cls(dsn)
        reuse = os.getenv("LLM_TEXT_LIVE_FROM_DATABASE_URL", "0")
        if reuse not in {"0", "1"}:
            raise ValueError("Invalid live database opt-in")
        if reuse == "0":
            return None
        # Explicit opt-in for a verified direct-session durable database URL.
        # subscribe() still challenges the actual PostgreSQL lock namespace.
        from .gpu_nanbeige_policy import require_shared_gpu_database_url
        url = require_shared_gpu_database_url(os.getenv("LLM_TEXT_DATABASE_URL"))
        return cls(url.replace("postgresql+psycopg://", "postgresql://", 1))

    def subscribe(self, store: JobStore, client: str, request_id: str) -> LiveListener:
        import psycopg
        from psycopg import sql
        address = StreamAddress.owned(client, request_id)
        connection = psycopg.connect(
            self._dsn, autocommit=True, connect_timeout=3,
            options="-c statement_timeout=2000 -c lock_timeout=1000",
        )
        try:
            # A random lock challenge proves the listener and durable store
            # share the same PostgreSQL database lock namespace. No schema
            # mutation or stored application data is needed.
            witness = int.from_bytes(os.urandom(8), "big", signed=True)
            locked = connection.execute(
                "SELECT pg_try_advisory_lock(%s)", (witness,)).fetchone()
            if not locked or not locked[0]:
                raise RuntimeError("live database binding unavailable")
            with store.connection_lock, store.session_factory() as session:
                if session.get_bind().dialect.name != "postgresql":
                    raise RuntimeError("live relay requires PostgreSQL")
                same_db = session.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"),
                                         {"key": witness})
                session.commit()
                if same_db is not False:
                    raise RuntimeError("live database binding mismatch")
            unlocked = connection.execute(
                "SELECT pg_advisory_unlock(%s)", (witness,)).fetchone()
            if not unlocked or not unlocked[0]:
                raise RuntimeError("live session binding unavailable")
            # A session-scoped shared lock advertises demand without persisting
            # stream preferences or modifying the canonical generation payload.
            row = connection.execute(
                "SELECT pg_try_advisory_lock_shared(%s)", (address.lock,)).fetchone()
            if not row or not row[0]:
                raise RuntimeError("live subscription unavailable")
            connection.execute(sql.SQL("LISTEN {}").format(sql.Identifier(address.channel)))
            return LiveListener(connection, address)
        except BaseException:
            connection.close()
            raise

    @staticmethod
    def owned_attempt(store: JobStore, client: str, job_id: str, run_id: str) -> str | None:
        # Internal use only; never expose a claim token in a response or log.
        with store.connection_lock, store.session_factory() as session:
            token = session.scalar(
                select(Run.claim_token).join(Job).where(
                    Job.id == job_id, Job.client_id == client,
                    Job.kind == "generation", Run.id == run_id,
                ))
            return token if isinstance(token, str) and token else None

    def publish(self, store: JobStore, run_id: str, token: str,
                sequence: int, delta: str) -> int | None:
        """Publish provisional text under the actual running attempt fence.

        None means no listener; a disconnected caller does not cancel a
        durable job. Never publish success or modify result_json here.
        """
        if not isinstance(delta, str) or not delta or len(delta.encode()) > MAX_TEXT_BYTES:
            raise ValueError("invalid live delta")
        with store.connection_lock, store.session_factory() as session:
            if session.get_bind().dialect.name != "postgresql":
                raise RuntimeError("live relay requires PostgreSQL")
            session.execute(text("SET LOCAL statement_timeout = '2000ms'"))
            session.execute(text("SET LOCAL lock_timeout = '1000ms'"))
            run = session.scalar(select(Run).where(
                Run.id == run_id, Run.claim_token == token, Run.status == "running",
            ).with_for_update())
            if run is None:
                raise RuntimeError("live attempt fence rejected")
            job = session.get(Job, run.job_id)
            if job is None or job.kind != "generation":
                raise RuntimeError("live job fence rejected")
            address = StreamAddress.owned(job.client_id, job.request_id)
            if session.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": address.lock}):
                session.commit()
                return None
            # <= 512 Unicode scalars per encrypted notification even for
            # JSON-escaped control characters; PostgreSQL limit < 8000 bytes.
            for offset in range(0, len(delta), 512):
                if not 0 <= sequence < MAX_EVENTS:
                    raise ValueError("live sequence exceeded")
                envelope = _seal(address, run_id, token, sequence, delta[offset:offset + 512])
                if len(envelope) > 7900:
                    raise ValueError("live event exceeded")
                session.execute(text("SELECT pg_notify(:channel, :payload)"),
                                {"channel": address.channel, "payload": envelope})
                sequence += 1
            session.commit()
            return sequence
