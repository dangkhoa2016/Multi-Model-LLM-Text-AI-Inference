"""Private DI bridge to existing durable authority, no provider activation.

An operator-owned runtime supplies an async completion context. The authority
is the actual existing JobStore; no parallel ledger or public gateway.
"""
from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from importlib.resources import files
from typing import Any

from .gpu_stage import GpuStageError, execute_fenced_gpu_run_hosted
from .jobs import JobStore
from .live_relay import PostgresLiveRelay
from .native_protocol import SCHEMA_ID, native_events, structured_request, text_request, validate_structured
from .registry import MODELS
from .engines.llama_cpp import observed_gpu_name

# Bounded provisional-relay coalescing. The first delta is published at once so
# first-content latency is unchanged; later deltas are batched by size or a
# short wall-clock window, then the tail is flushed before the terminal commit.
RELAY_BATCH_CHARS = 512
RELAY_FLUSH_SECONDS = 0.2


class NativeWorker:
    def __init__(self, runtime: Any, *, model_id: str, measure_vram: Callable[[], int],
                 live_relay: PostgresLiveRelay | None = None):
        if model_id not in MODELS or MODELS[model_id].runtime != "llama.cpp":
            raise ValueError("explicit canonical llama.cpp model required")
        self.runtime = runtime
        self.model_id = model_id
        self.measure_vram = measure_vram
        self.live_relay = live_relay
        self._active = False
        self._closed = False
        self._unhealthy = False
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def needs_replacement(self) -> bool:
        return self._closed or self._unhealthy

    async def _infer(self, body: dict, *, structured: bool,
                     on_delta: Callable[[str], Awaitable[None]] | None = None) -> tuple[dict, dict]:
        start = asyncio.get_running_loop().time()
        stage = "GPU_STAGE_INFERENCE_HTTP"
        try:
            pieces: list[str] = []
            terminal = None
            async with self.runtime.completion(body) as response:
                async for event, value in native_events(response, body["max_tokens"]):
                    if event == "content":
                        pieces.append(value)
                        if on_delta is not None:
                            # Provisional content only. Backpressure is bounded;
                            # sink failure aborts the stream, never retries it.
                            async with asyncio.timeout(5):
                                await on_delta(value)
                    else:
                        terminal = value
                if terminal is None or not "".join(pieces).strip():
                    raise ValueError("incomplete result")
            # The runtime context must finish identity/cleanup checks before
            # the durable authority is allowed to commit.
            content = "".join(pieces)
            stage = "GPU_STAGE_RESULT_INVALID"
            result = {"model": self.model_id, "finish_reason": terminal["finish_reason"]}
            if structured:
                result.update(type="json", schema_id=SCHEMA_ID, json=validate_structured(content, terminal))
            else:
                result.update(type="text", text=content)
            stage = "GPU_STAGE_GPU_METRICS"
            usage = terminal["usage"]
            model = MODELS[self.model_id]
            metrics: dict[str, Any] = {
                "mock": False, "backend": "llama.cpp", "gpu": await asyncio.to_thread(observed_gpu_name),
                "quantization": model.quantization, "model_revision": model.revision,
                "input_tokens": usage["prompt_tokens"], "output_tokens": usage["completion_tokens"],
                "total_tokens": usage["total_tokens"],
                "observed_gpu_memory_mib": await asyncio.to_thread(self.measure_vram),
                "worker_elapsed_seconds": round(asyncio.get_running_loop().time() - start, 3),
                **terminal.get("timing_metrics", {}),
            }
            runtime_metrics = response.extensions.get("llm_text_runtime_metrics", {})
            for key in ("runtime_startup_seconds", "inference_http_seconds", "runtime_reused"):
                if key in runtime_metrics:
                    metrics[key] = runtime_metrics[key]
            load_id = getattr(self.runtime, "load_id", None)
            if load_id is not None:
                metrics["runtime_load_id"] = load_id
            return result, metrics
        except GpuStageError:
            self._unhealthy = True
            raise
        except Exception:
            self._unhealthy = True
            raise GpuStageError(stage) from None

    async def run(self, store: JobStore, run_id: str, claim_token: str, payload: dict, *,
                  app: str, function: str, environment: str,
                  on_delta: Callable[[str], Awaitable[None]] | None = None) -> bool:
        """Run once under the existing durable authority.

        Optional on_delta receives provisional text on the owner event loop.
        It is called only after the fenced start. A consumer must not publish
        terminal success until this method returns True (durable commit).
        Callback errors are inference failures, not retry triggers. This
        interface is in-process; it is not a cross-container event transport.
        """
        loop = asyncio.get_running_loop()
        if self._closed or self._active or (self._loop is not None and self._loop is not loop):
            raise RuntimeError("native worker unavailable")
        self._loop = loop
        self._active = True
        invoked = False
        gate = threading.Lock()
        cancelled = threading.Event()
        sequence = 0
        relay = self.live_relay
        relay_buffer: list[str] = []
        relay_started = 0.0
        first_delta = True
        inference_task: asyncio.Task | None = None

        async def flush_relay() -> None:
            nonlocal sequence, relay, relay_started
            if relay is None or not relay_buffer:
                relay_buffer.clear()
                relay_started = 0.0
                return
            text = "".join(relay_buffer)
            relay_buffer.clear()
            relay_started = 0.0
            next_sequence = await asyncio.to_thread(
                relay.publish, store, run_id, claim_token, sequence, text)
            if next_sequence is None:
                relay = None
            else:
                sequence = next_sequence

        async def relay_delta(value: str) -> None:
            nonlocal relay_started, first_delta
            if relay is not None:
                relay_buffer.append(value)
                now = loop.time()
                if first_delta:
                    first_delta = False
                    await flush_relay()
                elif (sum(len(part) for part in relay_buffer) >= RELAY_BATCH_CHARS
                      or (relay_started and now - relay_started >= RELAY_FLUSH_SECONDS)):
                    await flush_relay()
                elif not relay_started:
                    relay_started = now
            if on_delta is not None:
                await on_delta(value)

        async def invoke(body: dict, structured: bool, sink: Callable[[str], Awaitable[None]] | None):
            nonlocal inference_task
            inference_task = asyncio.current_task()
            try:
                if cancelled.is_set():
                    raise GpuStageError("GPU_STAGE_INFERENCE_HTTP")
                result = await self._infer(body, structured=structured, on_delta=sink)
                # Flush the coalesced tail before the durable terminal commit.
                await flush_relay()
                if cancelled.is_set():
                    raise GpuStageError("GPU_STAGE_INFERENCE_HTTP")
                return result
            except asyncio.CancelledError:
                # The synchronous authority must receive a fixed failure code
                # only after the actual HTTP context has finished unwinding.
                raise GpuStageError("GPU_STAGE_INFERENCE_HTTP") from None
            finally:
                inference_task = None

        def infer(data: dict) -> tuple[dict, dict]:
            nonlocal invoked
            with gate:
                if invoked or cancelled.is_set():
                    raise GpuStageError("GPU_STAGE_PAYLOAD_INVALID")
                invoked = True
                try:
                    structured = data.get("response_format", {}).get("type") == "json_schema"
                    if structured:
                        grammar = files(__package__).joinpath(f"{SCHEMA_ID}.gbnf").read_bytes()
                        body = structured_request(data, grammar)
                    else:
                        body = text_request(data, self.model_id)
                except Exception:
                    raise GpuStageError("GPU_STAGE_PAYLOAD_INVALID") from None
                sink = relay_delta if not structured and (relay is not None or on_delta is not None) else None
                future = asyncio.run_coroutine_threadsafe(invoke(body, structured, sink), loop)
            result = future.result()
            if cancelled.is_set():
                raise GpuStageError("GPU_STAGE_INFERENCE_HTTP")
            return result

        task = asyncio.create_task(asyncio.to_thread(
            execute_fenced_gpu_run_hosted, store, run_id, claim_token, payload, infer,
            expected_model_id=self.model_id, expected_worker_app=app,
            expected_worker_function=function, expected_worker_environment=environment,
        ))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled.set()
            self._closed = True
            # Cancel the coroutine, not the cross-thread Future: cancelling
            # the latter would report completion before HTTP cleanup finishes.
            if inference_task is not None:
                inference_task.cancel()

            async def settle_and_close():
                try:
                    await task
                finally:
                    await self.runtime.aclose()

            cleanup = asyncio.create_task(settle_and_close())
            # Repeated cancellation must not abandon the fenced authority or
            # close an active transport. An already committed result remains
            # authoritative; cancellation is not a durable rollback.
            while not cleanup.done():
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    continue
            cleanup.result()
            raise
        finally:
            self._active = False

    async def aclose(self) -> None:
        if self._active:
            raise RuntimeError("native worker active")
        self._closed = True
        await self.runtime.aclose()
