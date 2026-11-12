"""Fail-closed Bearer authentication with bounded per-peer lockout."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field

from starlette.requests import Request

from .config import Settings


@dataclass
class PeerState:
    failures: deque[float] = field(default_factory=deque)
    blocked_until: float = 0.0
    requests: deque[float] = field(default_factory=deque)


class AccessGuard:
    def __init__(self, settings: Settings, clock=None):
        self.settings = settings
        self.clock = clock or time.monotonic
        self.lock = threading.RLock()
        self.peers: OrderedDict[str, PeerState] = OrderedDict()
        self.maximum_peers = 4096
        self.process_requests: deque[float] = deque()

    @staticmethod
    def peer(request: Request) -> str:
        client = request.scope.get("client")
        host = client[0] if client and isinstance(client[0], str) else ""
        try:
            return ipaddress.ip_address(host).compressed
        except ValueError:
            return "unidentified-peer"  # never read untrusted X-Forwarded-For

    def state(self, peer: str) -> PeerState:
        if peer in self.peers:
            self.peers.move_to_end(peer)
            return self.peers[peer]
        if len(self.peers) >= self.maximum_peers:
            # Do not permit brute-force attackers to evict an active lockout.
            # If all slots are blocked, new unknown peers fail closed instead.
            now = self.clock()
            removable = next((key for key, entry in self.peers.items()
                              if entry.blocked_until <= now
                              and not any(ts > now - 300 for ts in entry.failures)), None)
            if removable is None:
                return PeerState(blocked_until=self.clock() + 900)
            del self.peers[removable]
        state = PeerState()
        self.peers[peer] = state
        return state

    def authenticate(self, peer: str, authorization: str | None) -> tuple[str | None, int | None]:
        with self.lock:
            now = self.clock()
            state = self.state(peer)
            if state.blocked_until > now:
                return None, max(1, int(state.blocked_until - now + 0.999))
            token = ""
            if authorization and authorization[:7].lower() == "bearer ":
                token = authorization[7:]
            identified: str | None = None
            if 24 <= len(token) <= 1024 and token.isascii() and token.isprintable():
                if self.settings.owner_token and hmac.compare_digest(token, self.settings.owner_token):
                    identified = "owner"
                else:
                    digest = hashlib.sha256(token.encode("ascii")).hexdigest()
                    for client_id, valid_hashes in (self.settings.client_key_hashes or {}).items():
                        if any(hmac.compare_digest(digest, candidate) for candidate in valid_hashes):
                            identified = client_id
                            break
            if identified is not None:
                state.failures.clear()
                return identified, None
            state.failures = deque(t for t in state.failures if t > now - 300)
            state.failures.append(now)
            if len(state.failures) >= 3:
                state.blocked_until = now + 900
                return None, 900
            return None, None

    def allow_pre_auth(self, peer: str) -> int | None:
        """Enforce both process and peer budgets BEFORE attempting token verification.

        No trusted proxy parsing is performed here. A process-wide limit also
        bounds abusive traffic arriving from many different peer identities.
        This local limit is not a distributed quota or a global spend ceiling.
        """
        with self.lock:
            now = self.clock()
            while self.process_requests and self.process_requests[0] <= now - 60:
                self.process_requests.popleft()
            if len(self.process_requests) >= self.settings.max_requests_per_minute_per_process:
                return 60
            state = self.state(peer)
            while state.requests and state.requests[0] <= now - 60:
                state.requests.popleft()
            if len(state.requests) >= self.settings.max_requests_per_minute_per_peer:
                return 60
            state.requests.append(now)
            self.process_requests.append(now)
            return None

    def allow_public(self, peer: str) -> int | None:
        """Compatibility alias for the original public request limiter."""
        return self.allow_pre_auth(peer)
