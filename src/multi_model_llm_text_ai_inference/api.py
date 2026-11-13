"""CPU-only FastAPI entrypoint: public GETs never touch GPU workers."""
from __future__ import annotations

import re
import time
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse

from . import __version__
from .auth_guard import AccessGuard
from .config import Settings
from .database import Base, make_engine, make_session_factory, verify_schema_revision
from .dispatcher import dispatch
from .jobs import IdempotencyMismatch, JobStore, RetryNotAllowed
from .quotas import QuotaExceeded
from .landing import render_landing
from .registry import ALIASES, MODELS, resolve_model
from .security_monitor import SecurityMonitor
from .schemas import BenchmarkRequest, GenerationRequest


def create_api(settings: Settings | None = None, *, store: JobStore | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    if store is None:
        engine = make_engine(settings.database_url)
        # Offline convenience only. Production PostgreSQL schemas must be migrated explicitly.
        if engine.dialect.name == "sqlite":
            Base.metadata.create_all(engine)
        else:
            verify_schema_revision(engine)
        store = JobStore(make_session_factory(engine), settings)
    guard = AccessGuard(settings)
    monitor = SecurityMonitor(audit_enabled=settings.access_audit_enabled,
                              max_audit_events_per_minute=settings.max_audit_events_per_minute)
    api = FastAPI(title="Multi-Model LLM Text AI Inference", version=__version__,
                  docs_url=None, redoc_url=None, openapi_url=None)
    api.state.store = store
    api.state.settings = settings
    api.state.guard = guard
    api.state.monitor = monitor

    @api.exception_handler(RequestValidationError)
    async def safe_validation_error(_request: Request, exception: RequestValidationError):
        # Default FastAPI exception serializes `input`, which may contain financial PII.
        fields = [{"location": [str(x) for x in error.get("loc", ())],
                   "error_type": str(error.get("type", "invalid"))} for error in exception.errors()]
        return JSONResponse(status_code=422, content={"detail": "Invalid request schema", "fields": fields},
                            headers={"Cache-Control": "no-store"})

    @api.middleware("http")
    async def access_control(request: Request, call_next):
        path = request.url.path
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
        # All paths (including unknown URLs) consume a pre-auth request budget.
        retry = guard.allow_pre_auth(peer)
        if retry is not None:
            rejection = "preauth_rate"
            return finish(JSONResponse({"detail": "Request rate limit reached before authentication"},
                                       status_code=429, headers={"Retry-After": str(retry)}))
        if path.startswith("/v1/") and not (path == "/v1/models" and request.method == "GET"):
            client, retry = guard.authenticate(peer, request.headers.get("authorization"))
            if client is None:
                if retry is not None:
                    rejection = "auth_lockout"
                    return finish(JSONResponse({"detail": "Too many failed authentication attempts"},
                                               status_code=429, headers={"Retry-After": str(retry)}))
                rejection = "auth_invalid"
                return finish(JSONResponse({"detail": "Invalid or missing bearer token"},
                                           status_code=401, headers={"WWW-Authenticate": "Bearer"}))
            request.state.client_id = client
        if request.method in {"POST", "PUT", "PATCH"} and path.startswith("/v1/"):
            supplied = request.headers.get("content-length")
            if supplied and (not supplied.isdigit() or int(supplied) > settings.max_request_bytes):
                rejection = "oversized_body"
                return finish(JSONResponse({"detail": "Request too large"}, status_code=413))
            chunks = []
            current_size = 0
            async for chunk in request.stream():
                current_size += len(chunk)
                if current_size > settings.max_request_bytes:
                    rejection = "oversized_body"
                    return finish(JSONResponse({"detail": "Request too large"}, status_code=413))
                chunks.append(chunk)
            request._body = b"".join(chunks)
        try:
            response = await call_next(request)
        except Exception:
            monitor.record(path=path, method=request.method, status_code=500,
                           duration_ms=(time.perf_counter() - began) * 1000)
            raise
        if response.status_code == 422:
            rejection = "validation"
        elif response.status_code == 409:
            rejection = "idempotency_conflict"
        elif response.status_code == 429:
            rejection = "submission_quota"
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
        <code>GET /v1/jobs/{job_id}</code> and <code>GET /v1/jobs/by-request/{request_id}</code>.
        Send <code>Authorization: Bearer YOUR_PRIVATE_TOKEN</code> on protected calls.
        All job responses in this foundation are explicitly synthetic CPU mock results.
        No GPU workers are loaded. Job ownership is scoped by the authenticated client.
        See the repository <code>docs/API_CONTRACT.md</code> for examples.</p>
        <p><a href="/">Home</a></p></html>""")

    @api.get("/health")
    def health():
        return {"status": "ok", "version": __version__, "component": "cpu_gateway",
                "mode": settings.mode, "gpu_checked": False}

    @api.get("/v1/models")
    def models():
        return {"models": [model.public() for model in MODELS.values() if not model.optional],
                "aliases": ALIASES, "availability_basis": "configuration_only"}

    @api.get("/v1/models/{model_id}")
    def model_detail(model_id: str):
        try:
            model = resolve_model(model_id)
        except KeyError as exc:
            raise HTTPException(404, "Model not found") from exc
        return model.detail()

    def validate_key(value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}", value):
            raise HTTPException(422, "Invalid Idempotency-Key")
        return value

    def submit(*, client: str, request_id: str, key: str | None, payload: dict,
               model_list: list[str], kind: str) -> JSONResponse:
        try:
            result, created = store.submit(client_id=client, request_id=request_id,
                                           idempotency_key=validate_key(key),
                                           payload=payload, models=model_list, kind=kind)
        except IdempotencyMismatch as exc:
            raise HTTPException(409, str(exc)) from exc
        except QuotaExceeded as exc:
            raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.retry_after)}) from exc
        if created:
            # CPU-only, synchronous synthetic dispatch. Never issue a GPU call.
            try:
                dispatch(store, result["job_id"], settings.mode)
            except Exception:
                # Claim/dispatch might have an unknown outcome; inspect the job.
                pass
            result = store.get(client, result["job_id"]) or result
        return JSONResponse(result, status_code=202 if created else 200,
                            headers={"Location": f'/v1/jobs/{result["job_id"]}'})

    @api.post("/v1/jobs/generations")
    def create_generation(payload: GenerationRequest, request: Request,
                          idempotency_key: str | None = Header(default=None)):
        try:
            model = resolve_model(payload.model)
        except KeyError as exc:
            raise HTTPException(422, "Unknown, disabled, or unsupported model") from exc
        return submit(client=request.state.client_id, request_id=str(payload.request_id),
                      key=idempotency_key, payload=payload.model_dump(mode="json", by_alias=True),
                      model_list=[model.model_id], kind="generation")

    @api.post("/v1/jobs/benchmarks")
    def create_benchmark(payload: BenchmarkRequest, request: Request,
                         idempotency_key: str | None = Header(default=None)):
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
        return submit(client=request.state.client_id, request_id=str(payload.request_id),
                      key=idempotency_key, payload=stored_payload,
                      model_list=resolved, kind="benchmark")

    @api.get("/v1/jobs/by-request/{request_id}")
    def get_job_by_request(request_id: UUID, request: Request):
        try:
            job = store.by_request(request.state.client_id, str(request_id), poll=True)
        except QuotaExceeded as exc:
            raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.retry_after)}) from exc
        if job is None:
            raise HTTPException(404, "Job not found")
        return job

    @api.get("/v1/jobs/{job_id}")
    def get_job(job_id: UUID, request: Request):
        try:
            job = store.get(request.state.client_id, str(job_id), poll=True)
        except QuotaExceeded as exc:
            raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.retry_after)}) from exc
        if job is None:
            raise HTTPException(404, "Job not found")
        return job

    @api.post("/v1/jobs/{job_id}/runs/{run_id}/retry")
    def retry_confirmed_failure(job_id: UUID, run_id: UUID, request: Request):
        try:
            result = store.retry_failed(request.state.client_id, str(job_id), str(run_id))
        except RetryNotAllowed as exc:
            raise HTTPException(409, str(exc)) from exc
        except QuotaExceeded as exc:
            raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.retry_after)}) from exc
        # Retry is never performed for an uncertain or still-running attempt.
        dispatch(store, result["job_id"], settings.mode)
        return JSONResponse(store.get(request.state.client_id, result["job_id"]) or result,
                            status_code=202)

    @api.get("/v1/ops/metrics")
    def operations_metrics(request: Request):
        if request.state.client_id != "owner":
            raise HTTPException(404, "Not found")
        return {**store.metrics(), **store.stale_snapshot(), **monitor.snapshot()}

    return api


def production_app() -> FastAPI:
    return create_api()
