"""Privacy-minimizing, bounded CPU gateway metrics and optional access audit.

No client identities, free-form URL paths, prompts, headers, or request IDs are
recorded. Counters reset on process restart; they are NOT cluster-wide metrics.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque

logger = logging.getLogger("multi_model_llm_text_ai_inference.access")
ROUTES = frozenset({"landing", "api_docs", "health", "models", "model_detail",
                    "generation", "chat_completions", "benchmark", "job_status", "job_recovery", "metrics", "other"})
REJECTIONS = frozenset({"auth_invalid", "auth_lockout", "preauth_rate", "oversized_body",
                        "inflight_overload", "body_timeout", "database_unavailable", "security_backend_unavailable", "validation",
                        "submission_quota", "idempotency_conflict"})


def route_label(path: str) -> str:
    """Keep a fixed set of labels rather than accepting attacker-controlled paths."""
    if path == "/":
        return "landing"
    if path == "/docs/api":
        return "api_docs"
    if path == "/health":
        return "health"
    if path == "/v1/models":
        return "models"
    if path.startswith("/v1/models/"):
        return "model_detail"
    if path == "/v1/chat/completions":
        return "chat_completions"
    if path == "/v1/jobs/generations":
        return "generation"
    if path == "/v1/jobs/benchmarks":
        return "benchmark"
    if path.startswith("/v1/jobs/by-request/"):
        return "job_recovery"
    if path.startswith("/v1/jobs/"):
        return "job_status"
    if path == "/v1/ops/metrics":
        return "metrics"
    return "other"


class SecurityMonitor:
    def __init__(self, *, audit_enabled: bool = False, max_audit_events_per_minute: int = 120,
                 clock=None):
        self.audit_enabled = audit_enabled
        self.max_audit_events_per_minute = max_audit_events_per_minute
        self.clock = clock or time.monotonic
        self.started = self.clock()
        self.lock = threading.Lock()
        self.responses = {str(x): 0 for x in (200, 202, 400, 401, 403, 404, 408, 409, 413, 422, 429, 500, 502, 503, 504)}
        self.route_counts = {label: 0 for label in sorted(ROUTES)}
        self.rejections = {label: 0 for label in sorted(REJECTIONS)}
        self.total = 0
        self.duration_ms_total = 0.0
        self.duration_ms_max = 0.0
        self.audit_window: deque[float] = deque()
        self.audit_events_dropped = 0

    def record(self, *, path: str, method: str, status_code: int,
               duration_ms: float, rejection: str | None = None) -> None:
        route = route_label(path)
        # Non-allowlisted method names are never logged; no free-form input.
        safe_method = method if method in {"GET", "POST", "PUT", "PATCH", "DELETE"} else "OTHER"
        status = str(status_code) if str(status_code) in self.responses else "other"
        elapsed = min(max(duration_ms, 0.0), 3_600_000.0)
        should_log = False
        with self.lock:
            self.total += 1
            self.responses[status] = self.responses.get(status, 0) + 1
            self.route_counts[route] += 1
            self.duration_ms_total += elapsed
            self.duration_ms_max = max(self.duration_ms_max, elapsed)
            if rejection in self.rejections:
                self.rejections[rejection] += 1
            if self.audit_enabled:
                now = self.clock()
                while self.audit_window and self.audit_window[0] <= now - 60:
                    self.audit_window.popleft()
                if len(self.audit_window) < self.max_audit_events_per_minute:
                    self.audit_window.append(now)
                    should_log = True
                else:
                    self.audit_events_dropped += 1
        if should_log:
            # Never log the raw URL, authorization header, identity, or payload.
            logger.info(json.dumps({"event": "gateway_access", "route": route,
                                    "method": safe_method, "status": status,
                                    "duration_ms": round(elapsed, 2),
                                    "rejection": rejection if rejection in REJECTIONS else None},
                                   sort_keys=True))

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "http_metrics_scope": "gateway_process_only", "audit_enabled": self.audit_enabled,
                "uptime_seconds": round(max(0.0, self.clock() - self.started), 2),
                "http_requests_total": self.total, "http_status_counts": dict(self.responses),
                "route_counts": dict(self.route_counts),
                "pre_route_rejection_reasons": dict(self.rejections),
                "http_latency_ms_mean": round(self.duration_ms_total / self.total, 2) if self.total else 0.0,
                "http_latency_ms_max": round(self.duration_ms_max, 2),
                "audit_events_dropped": self.audit_events_dropped,
            }
