"""Bounded HTTP transport for an externally owned, private native runtime.

The owner supplies artifact/server identity verification. This adapter neither
launches nor stops a model process, and does not alter durable admission.
"""
from __future__ import annotations

import asyncio
import math
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx


class NativeHTTP:
    def __init__(self, *, port: int, verify_identity: Callable[[], None],
                 deadline_seconds: float = 90.0, read_seconds: float = 20.0):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Invalid local runtime port")
        if not callable(verify_identity):
            raise ValueError("Runtime identity verifier required")
        if not (math.isfinite(deadline_seconds) and math.isfinite(read_seconds)
                and 0 < read_seconds <= deadline_seconds <= 600):
            raise ValueError("Invalid native deadline")
        self._endpoint = f"http://127.0.0.1:{port}/v1/chat/completions"
        self._verify_identity = verify_identity
        self._deadline = deadline_seconds
        self._read = read_seconds
        self._client: httpx.AsyncClient | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._active = False
        self._closed = False
        self._fenced = False

    @asynccontextmanager
    async def completion(self, body: dict) -> AsyncIterator[httpx.Response]:
        loop = asyncio.get_running_loop()
        if (self._closed or self._active or self._fenced
                or (self._loop is not None and self._loop is not loop)):
            raise RuntimeError("Native HTTP runtime unavailable")
        self._loop = loop
        self._active = True
        try:
            async with asyncio.timeout(self._deadline):
                self._verify_identity()
                if self._client is None:
                    self._client = httpx.AsyncClient(
                        trust_env=False, follow_redirects=False,
                        timeout=httpx.Timeout(self._read, connect=min(3.0, self._read)),
                        limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
                    )
                started = loop.time()
                async with self._client.stream("POST", self._endpoint, json=body,
                                               headers={"Accept": "text/event-stream",
                                                        "Accept-Encoding": "identity"}) as response:
                    if response.status_code != 200:
                        raise RuntimeError("Native HTTP request rejected")
                    yield response
                elapsed = loop.time() - started
                self._verify_identity()
                # Request-scoped metadata, only after successful stream cleanup
                # and identity verification. Includes SSE consumer backpressure.
                response.extensions["llm_text_runtime_metrics"] = {
                    "inference_http_seconds": round(elapsed, 3),
                }
        except BaseException:
            # No automatic retry after a possibly executed inference.
            self._fenced = True
            raise
        finally:
            self._active = False

    async def aclose(self) -> None:
        if self._active:
            raise RuntimeError("Native HTTP runtime active")
        self._closed = True
        if self._client is not None:
            await self._client.aclose()
            self._client = None
