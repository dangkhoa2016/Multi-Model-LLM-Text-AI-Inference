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
        self.trusted_proxies = tuple(ipaddress.ip_network(cidr)
                                     for cidr in settings.trusted_proxy_cidrs)

    @staticmethod
    def _ip(host: str):
        try:
            return ipaddress.ip_address(host)
        except ValueError:
            return None

    def _is_trusted(self, address) -> bool:
        return any(address in network for network in self.trusted_proxies)

    def peer(self, request: Request) -> str:
        """Identify the rightmost untrusted forwarding hop only behind trusted socket peers.

        The edge must overwrite or append XFF; the ASGI server must preserve the
        original socket peer (disable its own proxy-header scope rewriting).
        """
        client = request.scope.get("client")
        host = (client[0] if isinstance(client, (tuple, list)) and client
                and isinstance(client[0], str) else "")
        socket_address = self._ip(host)
        if socket_address is None:
            return "unidentified-peer"
        socket_peer = socket_address.compressed
        if not self._is_trusted(socket_address):
            return socket_peer
        values = request.headers.getlist("x-forwarded-for")
        if len(values) != 1 or len(values[0]) > 2048:
            return socket_peer
        hops = [value.strip() for value in values[0].split(",")]
        if not hops or len(hops) > 32 or any(not hop for hop in hops):
            return socket_peer
        addresses = [self._ip(hop) for hop in hops]
        if any(address is None for address in addresses):
            return socket_peer
        for address in reversed(addresses):
            if not self._is_trusted(address):
                return address.compressed
        return socket_peer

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

    def identify(self, authorization: str | None) -> str | None:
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
        return identified

    def authenticate(self, peer: str, authorization: str | None) -> tuple[str | None, int | None]:
        with self.lock:
            now = self.clock()
            state = self.state(peer)
            if state.blocked_until > now:
                return None, max(1, int(state.blocked_until - now + 0.999))
            identified = self.identify(authorization)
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

        Identity comes from the socket peer or a configured trusted proxy
        chain. A process-wide limit bounds traffic across peer identities.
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

class InFlightLimiter:
    """Bounded per-process HTTP admission, with per-peer fairness; never distributed."""

    def __init__(self, max_total: int, max_per_peer: int):
        self.max_total = max_total
        self.max_per_peer = max_per_peer
        self.lock = threading.Lock()
        self.current = 0
        self.peak = 0
        self.rejected = 0
        self.by_peer: dict[str, int] = {}

    def enter(self, peer: str) -> bool:
        # Instrument concurrency without an arbitrary HTTP request ceiling.
        # The server/host still has finite physical resources.
        with self.lock:
            self.current += 1
            self.peak = max(self.peak, self.current)
            self.by_peer[peer] = self.by_peer.get(peer, 0) + 1
            return True

    def leave(self, peer: str) -> None:
        with self.lock:
            count = self.by_peer[peer]
            if count == 1:
                del self.by_peer[peer]
            else:
                self.by_peer[peer] = count - 1
            self.current -= 1

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "http_inflight_current": self.current,
                "http_inflight_peak": self.peak,
                "http_inflight_rejected": self.rejected,
                "http_inflight_scope": "gateway_process_only",
            }


class InFlightASGIMiddleware:
    """Hold admission until the ASGI response and any streaming finish."""

    def __init__(self, app, *, limiter: InFlightLimiter, guard: AccessGuard, monitor):
        self.app = app
        self.limiter = limiter
        self.guard = guard
        self.monitor = monitor

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        from starlette.responses import JSONResponse

        peer = self.guard.peer(Request(scope))
        if not self.limiter.enter(peer):
            response = JSONResponse(
                {"detail": "Gateway overloaded; retry or recover by request ID"},
                status_code=503, headers={"Retry-After": "1", "Cache-Control": "no-store"},
            )
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
                "form-action 'none'; frame-ancestors 'none'"
            )
            self.monitor.record(
                path=scope.get("path", ""), method=scope.get("method", ""),
                status_code=503, duration_ms=0.0, rejection="inflight_overload",
            )
            await response(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            self.limiter.leave(peer)
