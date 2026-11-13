"""CPU-only FastAPI entrypoint: public GETs never touch GPU workers."""
from __future__ import annotations

import asyncio
import re
import time
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError, TimeoutError as SQLAlchemyTimeoutError

from . import __version__
from .auth_guard import AccessGuard, InFlightASGIMiddleware, InFlightLimiter
from .redis_guard import GuardUnavailable, RedisAccessGuard
from .chat_completions import ChatRequest, completed_response, error_response, job_headers, live_response
from .config import Settings
from .database import Base, make_engine, make_session_factory, verify_schema_revision
from .dispatcher import GPU_MODELS, dispatch
from .jobs import IdempotencyMismatch, JobNotFound, JobStore, RetryNotAllowed, ModelAdmissionError
from .landing import render_landing
from .live_relay import LiveListener, PostgresLiveRelay
from .native_protocol import NANBEIGE
from .registry import ALIASES, MODELS, resolve_model
from .security_monitor import SecurityMonitor
from .schemas import BenchmarkRequest, GenerationRequest


_CHAT_PATH = "/v1/chat/completions"
# Total dispatch + stream deadline. A cold L40S first token has been observed
# near 60s, so the durable generation needs time to finish after first content.
_CHAT_WAIT_SECONDS = 240.0
_CHAT_POLL_SECONDS = 0.5


def create_api(settings: Settings | None = None, *, store: JobStore | None = None,
               live_relay: PostgresLiveRelay | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    if live_relay is not None:
        try:
            live_route = settings.resolve_route(NANBEIGE)
        except (KeyError, ValueError):
            live_relay = None
        else:
            if live_route.execution_mode != "modal-gpu-nanbeige-q8":
                live_relay = None
    if store is None:
        engine = make_engine(
            settings.database_url, pool_size=settings.postgres_pool_size,
            max_overflow=settings.postgres_max_overflow,
            pool_timeout=settings.postgres_pool_timeout_seconds,
            statement_timeout_ms=settings.postgres_statement_timeout_ms,
            lock_timeout_ms=settings.postgres_lock_timeout_ms,
        )
        # Offline convenience only. Production PostgreSQL schemas must be migrated explicitly.
        if engine.dialect.name == "sqlite":
            Base.metadata.create_all(engine)
        else:
            verify_schema_revision(engine)
        store = JobStore(make_session_factory(engine), settings)
    guard = RedisAccessGuard(settings) if settings.redis_url else AccessGuard(settings)
    inflight = InFlightLimiter(settings.max_inflight_requests, settings.max_inflight_requests_per_peer)
    monitor = SecurityMonitor(audit_enabled=settings.access_audit_enabled,
                              max_audit_events_per_minute=settings.max_audit_events_per_minute)
    api = FastAPI(title="Multi-Model LLM Text AI Inference", version=__version__,
                  docs_url=None, redoc_url=None, openapi_url=None)
    api.state.store = store
    api.state.settings = settings
    api.state.guard = guard
    api.state.inflight = inflight
    api.state.monitor = monitor

    @api.exception_handler(RequestValidationError)
    async def safe_validation_error(_request: Request, exception: RequestValidationError):
        if _request.url.path.endswith(_CHAT_PATH):
            return error_response(422, "invalid_chat_request",
                                  "Unsupported or invalid text Chat Completions request")
        # Default FastAPI exception serializes `input`, which may contain financial PII.
        fields = [{"location": [str(x) for x in error.get("loc", ())],
                   "error_type": str(error.get("type", "invalid"))} for error in exception.errors()]
        return JSONResponse(status_code=422, content={"detail": "Invalid request schema", "fields": fields},
                            headers={"Cache-Control": "no-store"})

    @api.middleware("http")
    async def access_control(request: Request, call_next):
        # Normalize the ASGI mount prefix before applying authorization rules.
        # root_path is set by the ASGI host, not an untrusted request header.
        full_path = request.scope.get("path", request.url.path)
        mount = (request.scope.get("root_path") or "").rstrip("/")
        if mount and (full_path == mount or full_path.startswith(mount + "/")):
            path = full_path[len(mount):] or "/"
        else:
            path = full_path
        began = time.perf_counter()
        rejection: str | None = None

        def finish(response):
            # Protected data and operational telemetry must never be cached.
            response.headers["Cache-Control"] = (
                "no-store" if path.startswith("/v1/") or response.status_code >= 400 else "no-cache"
            )
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
                "form-action 'none'; frame-ancestors 'none'"
            )
            monitor.record(path=path, method=request.method, status_code=response.status_code,
                           duration_ms=(time.perf_counter() - began) * 1000,
                           rejection=rejection)
            return response

        peer = guard.peer(request)
        protected = path.startswith("/v1/") and not (
            path == "/v1/models" and request.method == "GET"
        )
        if protected:
            # Authenticate first: valid requests must not consume a shared
            # anonymous peer rate budget. Failed authentication remains locked out.
            try:
                if settings.redis_url:
                    client, retry = await asyncio.to_thread(
                        guard.authenticate, peer, request.headers.get("authorization"))
                else:
                    client, retry = guard.authenticate(peer, request.headers.get("authorization"))
            except GuardUnavailable:
                rejection = "security_backend_unavailable"
                return finish(JSONResponse({"detail": "Gateway security backend unavailable"},
                                           status_code=503, headers={"Retry-After": "2"}))
            if client is None:
                if retry is not None:
                    rejection = "auth_lockout"
                    return finish(JSONResponse({"detail": "Too many failed authentication attempts"},
                                               status_code=429, headers={"Retry-After": str(retry)}))
                rejection = "auth_invalid"
                return finish(JSONResponse({"detail": "Invalid or missing bearer token"},
                                           status_code=401, headers={"WWW-Authenticate": "Bearer"}))
            request.state.client_id = client
        else:
            # Keep anonymous/public traffic protection; no inference request
            # is throttled by this unauthenticated-only guard.
            try:
                retry = (await asyncio.to_thread(guard.allow_pre_auth, peer)
                         if settings.redis_url else guard.allow_pre_auth(peer))
            except GuardUnavailable:
                rejection = "security_backend_unavailable"
                return finish(JSONResponse({"detail": "Gateway security backend unavailable"},
                                           status_code=503, headers={"Retry-After": "2"}))
            if retry is not None:
                rejection = "preauth_rate"
                return finish(JSONResponse({"detail": "Public request rate limit reached"},
                                           status_code=429, headers={"Retry-After": str(retry)}))
        if request.method in {"POST", "PUT", "PATCH"} and path.startswith("/v1/"):
            chunks = []
            try:
                async with asyncio.timeout(settings.request_body_timeout_seconds):
                    async for chunk in request.stream():
                        chunks.append(chunk)
            except TimeoutError:
                rejection = "body_timeout"
                return finish(JSONResponse({"detail": "Request body timed out"}, status_code=408))
            request._body = b"".join(chunks)
            # Drop intermediate references before routing; a large body must
            # not stay duplicated in both the chunk list and request cache.
            # Parsing still requires finite RAM on the gateway host.
            chunks.clear()
        try:
            response = await call_next(request)
        except (OperationalError, SQLAlchemyTimeoutError):
            rejection = "database_unavailable"
            return finish(JSONResponse(
                {"detail": "Database temporarily unavailable; recover by request ID before retry"},
                status_code=503, headers={"Retry-After": "2"},
            ))
        except Exception:
            monitor.record(path=path, method=request.method, status_code=500,
                           duration_ms=(time.perf_counter() - began) * 1000)
            raise
        if response.status_code == 422:
            rejection = "validation"
        elif response.status_code == 409 and (
            path != _CHAT_PATH or getattr(request.state, "chat_idempotency_conflict", False)
        ):
            rejection = "idempotency_conflict"
        elif path == _CHAT_PATH and response.status_code == 503:
            rejection = "database_unavailable"
        return finish(response)

    @api.get("/", response_class=HTMLResponse)
    def welcome(lang: str = "en"):
        return HTMLResponse(render_landing(lang if lang in {"en", "vi"} else "en"))

    @api.get("/docs/api", response_class=HTMLResponse)
    def api_docs():
        return HTMLResponse("""<!doctype html><html lang="en"><meta charset="utf-8"><title>API contract</title>
        <style>body{font:16px/1.65 system-ui;max-width:800px;margin:50px auto;padding:0 20px}</style>
        <h1>Text inference API</h1><p>Public GET: <code>/</code>, <code>/health</code>,
        <code>/v1/models</code>. Protected: <code>/v1/models/{model_id}</code>,
        <code>POST /v1/jobs/generations</code>, <code>POST /v1/jobs/benchmarks</code>,
        <code>POST /v1/chat/completions</code> (text),
        <code>GET /v1/jobs/{job_id}</code> and <code>GET /v1/jobs/by-request/{request_id}</code>.
        Send <code>Authorization: Bearer YOUR_PRIVATE_TOKEN</code> on protected calls.
        The default mode emits synthetic CPU mock results. Private GPU inference requires an explicit
        model-specific mode and supports restricted single-model text generation.
        Job ownership is scoped by the authenticated client.
        See the repository <code>docs/API_CONTRACT.md</code> for examples.</p>
        <p><a href="/">Home</a></p></html>""")

    @api.get("/health")
    def health():
        return {"status": "ok", "version": __version__,
                "component": ("gpu_gateway" if settings.is_gpu_gateway
                              else "cpu_gateway"),
                "mode": settings.mode, "gpu_checked": False}

    @api.get("/v1/models")
    def models():
        if settings.mode == "modal":
            enabled = settings.enabled_models
            return {"models": [MODELS[key].public() for key in enabled],
                    "aliases": {key: value for key, value in ALIASES.items() if value in enabled},
                    "availability_basis": "configuration_only"}
        return {"models": [model.public() for model in MODELS.values() if not model.optional],
                "aliases": ALIASES, "availability_basis": "configuration_only"}

    @api.get("/v1/models/{model_id}")
    def model_detail(model_id: str):
        try:
            if settings.mode == "modal":
                model = MODELS[settings.resolve_route(model_id).model_id]
            else:
                model = resolve_model(model_id, allowed_optional_id=GPU_MODELS.get(settings.mode))
        except KeyError as exc:
            raise HTTPException(404, "Model not found") from exc
        return model.detail()

    def validate_key(value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}", value):
            raise HTTPException(422, "Invalid Idempotency-Key")
        return value

    def submit(*, client: str, request_id: str, key: str | None, payload: dict,
               model_list: list[str], kind: str) -> tuple[dict, bool]:
        try:
            result, created = store.submit(client_id=client, request_id=request_id,
                                           idempotency_key=validate_key(key),
                                           payload=payload, models=model_list, kind=kind)
        except IdempotencyMismatch as exc:
            raise HTTPException(409, str(exc)) from exc
        except ModelAdmissionError as exc:
            raise HTTPException(422, str(exc)) from exc
        if created:
            # GPU mode is a separate explicit opt-in, never used by CPU defaults.
            try:
                if settings.is_gpu_gateway:
                    dispatch(store, result["job_id"], settings.mode, payload=payload)
                else:
                    dispatch(store, result["job_id"], settings.mode)
            except Exception:
                # A failed dispatcher may never have claimed some queued runs.
                # Annotate ONLY those with no claim/side-effect markers; the
                # operator must still authorize recovery explicitly.
                try:
                    store.note_unclaimed_dispatch_failure(result["job_id"])
                except Exception:
                    # A DB outage can also prevent the annotation. Preserve the
                    # original durable request-ID recovery path, never re-spawn.
                    pass
            result = store.get(client, result["job_id"]) or result
        return result, created

    def job_response(result: dict, created: bool) -> JSONResponse:
        return JSONResponse(result, status_code=202 if created else 200,
                            headers={"Location": f'/v1/jobs/{result["job_id"]}'})

    def submit_generation(payload: GenerationRequest, client: str, idempotency_key: str | None):
        model_id = ALIASES.get(payload.model, payload.model)
        model = MODELS.get(model_id)
        if model is None:
            raise HTTPException(422, "Unknown, disabled, or unsupported model")
        # Durable replay precedes the current allowlist and GPU admission checks.
        normalized = payload.model_dump(mode="json", by_alias=True)
        return submit(client=client, request_id=str(payload.request_id),
                      key=idempotency_key, payload=normalized,
                      model_list=[model.model_id], kind="generation")

    @api.post("/v1/jobs/generations")
    def create_generation(payload: GenerationRequest, request: Request,
                          idempotency_key: str | None = Header(default=None)):
        return job_response(*submit_generation(payload, request.state.client_id, idempotency_key))

    @api.post(_CHAT_PATH)
    async def chat_completions(payload: ChatRequest, request: Request,
                               idempotency_key: str | None = Header(default=None)):
        client = request.state.client_id
        try:
            key = validate_key(idempotency_key)
            request_id = uuid5(NAMESPACE_URL, f"llm-text/chat/{client}/{key}") if key else uuid4()
            generation = payload.generation(request_id)
        except ValidationError:
            return error_response(422, "invalid_chat_request",
                                  "Unsupported or invalid text Chat Completions request")
        except HTTPException as exc:
            return error_response(exc.status_code, "invalid_chat_request", str(exc.detail))

        listener: LiveListener | None = None
        handed_off = False
        if (payload.stream and settings.is_gpu_gateway and live_relay is not None
                and ALIASES.get(generation.model, generation.model) == NANBEIGE):
            opening = asyncio.create_task(asyncio.to_thread(
                live_relay.subscribe, store, client, str(request_id)))
            try:
                listener = await asyncio.shield(opening)
            except asyncio.CancelledError:
                def close_abandoned(task):
                    if not task.cancelled():
                        try:
                            task.result().close()
                        except Exception:
                            pass
                opening.add_done_callback(close_abandoned)
                raise
            except Exception:
                return error_response(503, "live_subscription_unavailable",
                                      "Live stream unavailable before submission.")

        try:
            try:
                wait_seconds = min(_CHAT_WAIT_SECONDS, settings.chat_wait_seconds)
                deadline = time.monotonic() + wait_seconds
                job, created = await asyncio.wait_for(
                    asyncio.to_thread(submit_generation, generation, client, key),
                    timeout=max(0, deadline - time.monotonic()),
                )
            except TimeoutError:
                # A started dispatch may still finish; recover the same request.
                return error_response(504, "job_timeout",
                                      "Submission may still be running. Recover using Location.", {
                    "Location": f"/v1/jobs/by-request/{request_id}",
                    "X-Request-ID": str(request_id),
                })
            except HTTPException as exc:
                request.state.chat_idempotency_conflict = exc.status_code == 409
                code = "idempotency_conflict" if exc.status_code == 409 else "invalid_chat_request"
                return error_response(exc.status_code, code, str(exc.detail))
            except (OperationalError, SQLAlchemyTimeoutError):
                return error_response(503, "job_submission_unverified",
                                      "Job submission could not be verified. Recover using Location.", {
                    "Location": f"/v1/jobs/by-request/{request_id}",
                    "X-Request-ID": str(request_id),
                })
            if listener is not None and created and job["status"] in {"queued", "dispatching", "running"}:
                response = live_response(job, payload, listener=listener, store=store,
                                         client=client, deadline=deadline)
                handed_off = True
                return response
        finally:
            if listener is not None and not handed_off:
                listener.close()

        headers = job_headers(job)
        while job["status"] in {"queued", "dispatching", "running"}:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return error_response(504, "job_timeout", "Job is still pending. Recover using Location.",
                                      headers)
            await asyncio.sleep(min(remaining, _CHAT_POLL_SECONDS))
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                job = await asyncio.wait_for(
                    asyncio.to_thread(store.get, client, job["job_id"]), timeout=remaining,
                )
            except TimeoutError:
                return error_response(504, "job_timeout",
                                      "Job lookup timed out. Recover using Location.", headers)
            except (OperationalError, SQLAlchemyTimeoutError):
                return error_response(503, "job_lookup_failed",
                                      "Job lookup unavailable. Recover using Location.", headers)
            if job is None:
                return error_response(502, "job_missing", "Job unavailable. Recover using Location.",
                                      headers)
        if job["status"] == "completed":
            return completed_response(job, payload)
        if job["status"] in {"dispatch_uncertain", "execution_uncertain"}:
            return error_response(409, "job_uncertain", "Job outcome is uncertain. Recover using Location.",
                                  headers)
        return error_response(502, "job_failed", "Generation failed. See job at Location.", headers)

    @api.post("/v1/jobs/benchmarks")
    def create_benchmark(payload: BenchmarkRequest, request: Request,
                         idempotency_key: str | None = Header(default=None)):
        if settings.is_gpu_gateway:
            raise HTTPException(422, "Multi-model GPU benchmarks are not qualified")
        try:
            resolved = [resolve_model(item).model_id for item in payload.models]
        except KeyError as exc:
            raise HTTPException(422, "Unknown, disabled, or unsupported model") from exc
        if len(set(resolved)) != len(resolved):
            raise HTTPException(422, "Benchmark must compare distinct resolved models")
        stored_payload = payload.model_dump(mode="json", by_alias=True)
        # Only explicitly supplied fields override shared defaults. A nested
        # Pydantic ModelConfig otherwise serializes defaults and overwrites
        # unrelated shared settings for every model.
        stored_payload["model_configs"] = {
            key: config.model_dump(mode="json", exclude_unset=True)
            for key, config in payload.model_configs.items()
        }
        return job_response(*submit(client=request.state.client_id, request_id=str(payload.request_id),
                                    key=idempotency_key, payload=stored_payload,
                                    model_list=resolved, kind="benchmark"))

    @api.get("/v1/jobs/by-request/{request_id}")
    def get_job_by_request(request_id: UUID, request: Request):
        job = store.by_request(request.state.client_id, str(request_id), poll=True)
        if job is None:
            raise HTTPException(404, "Job not found")
        return job

    @api.get("/v1/jobs/{job_id}")
    def get_job(job_id: UUID, request: Request):
        job = store.get(request.state.client_id, str(job_id), poll=True)
        if job is None:
            raise HTTPException(404, "Job not found")
        return job

    @api.post("/v1/jobs/{job_id}/runs/{run_id}/retry")
    def retry_confirmed_failure(job_id: UUID, run_id: UUID, request: Request):
        try:
            result = store.retry_failed(request.state.client_id, str(job_id), str(run_id))
        except JobNotFound as exc:
            raise HTTPException(404, "Job not found") from exc
        except RetryNotAllowed as exc:
            raise HTTPException(409, str(exc)) from exc
        # A confirmed failed attempt receives a new, fenced queued run. If
        # dispatch fails before its claim, the operator can recover THAT run;
        # uncertain prior attempts are never replayed.
        try:
            dispatch(store, result["job_id"], settings.mode)
        except Exception:
            try:
                store.note_unclaimed_dispatch_failure(result["job_id"])
            except Exception:
                pass
        return JSONResponse(store.get(request.state.client_id, result["job_id"]) or result,
                            status_code=202)

    @api.get("/v1/ops/metrics")
    def operations_metrics(request: Request):
        if request.state.client_id != "owner":
            raise HTTPException(404, "Not found")
        return {**store.metrics(), **store.stale_snapshot(), **monitor.snapshot(), **inflight.snapshot()}

    api.add_middleware(InFlightASGIMiddleware, limiter=inflight, guard=guard, monitor=monitor)
    return api


def production_app() -> FastAPI:
    """Public/hosted ASGI factory: never silently downgrade to local SQLite."""
    import os

    from .config import require_postgresql_database_url

    url = require_postgresql_database_url(os.environ.get("LLM_TEXT_DATABASE_URL"))
    settings = Settings.from_environment()
    if settings.is_gpu_gateway:
        from .gpu_nanbeige_policy import require_shared_gpu_database_url
        require_shared_gpu_database_url(url)
    if not settings.redis_url.startswith("rediss://"):
        raise ValueError("Hosted gateway requires explicit TLS LLM_TEXT_REDIS_URL")
    if settings.is_gpu_gateway:
        return create_api(settings, live_relay=PostgresLiveRelay.from_environment())
    return create_api(settings)
