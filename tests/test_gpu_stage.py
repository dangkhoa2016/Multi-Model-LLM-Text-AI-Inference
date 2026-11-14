"""Offline private-GPU tests: no Modal/GPU calls or real customer data."""
from __future__ import annotations

import sys
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, Run, Job, make_engine, make_session_factory
from multi_model_llm_text_ai_inference.dispatcher import GPU_APP_NAME, GPU_WORKER_NAME
from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run
from multi_model_llm_text_ai_inference.jobs import JobStore

OWNER = "private-gpu-owner-token-12345678"


def payload():
    return {
        "request_id": str(uuid4()), "model": "finance_assistant",
        "purpose": "general_chat",
        "messages": [{"role": "user", "content": "synthetic-private-input-sentinel"}],
        "response_format": {"type": "text"},
        "model_config": {"temperature": 0, "max_output_tokens": 48},
    }


@pytest.fixture
def gpu(monkeypatch):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(
        gpu_worker_environment="ornith-private",
        owner_token=OWNER, mode="modal-gpu-ornith", gpu_ornith_enabled=True,
        max_outstanding_jobs_per_client=1, max_pending_runs_per_model=1,
        max_jobs_per_day_per_client=5, max_model_runs_per_day_per_client=5,
    )
    store = JobStore(make_session_factory(engine), settings)
    calls = []
    def from_name(app, name, *, environment_name):
        assert (app, name, environment_name) == (GPU_APP_NAME, GPU_WORKER_NAME, settings.gpu_worker_environment)
        def spawn(run_id, token, request):
            calls.append((run_id, token, request))
            return SimpleNamespace(object_id=f"fake-gpu-{len(calls)}")
        return SimpleNamespace(spawn=spawn)
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        Function=SimpleNamespace(from_name=from_name)))
    with TestClient(create_api(settings, store=store)) as client:
        yield client, store, calls
    engine.dispose()


def post(client, body):
    return client.post("/v1/jobs/generations",
        headers={"Authorization": f"Bearer {OWNER}"}, json=body)


def test_gpu_requires_explicit_optin_and_hard_limits():
    with pytest.raises(ValueError, match="explicit"):
        Settings(owner_token=OWNER, mode="modal-gpu-ornith")
    with pytest.raises(ValueError, match="LLM_TEXT_GPU_WORKER_ENVIRONMENT"):
        Settings(owner_token=OWNER, mode="modal-gpu-ornith", gpu_ornith_enabled=True)
    assert Settings(owner_token=OWNER).mode == "mock"


def test_gpu_worker_environment_is_required_and_loaded(monkeypatch):
    for key, value in {
        "LLM_TEXT_MODE": "modal-gpu-ornith",
        "LLM_TEXT_API_BEARER_TOKEN": OWNER,
        "LLM_TEXT_GPU_ORNITH_ENABLED": "1",
        "LLM_TEXT_MAX_OUTSTANDING_JOBS_PER_CLIENT": "1",
        "LLM_TEXT_MAX_PENDING_RUNS_PER_MODEL": "1",
        "LLM_TEXT_MAX_JOBS_PER_DAY_PER_CLIENT": "5",
        "LLM_TEXT_MAX_MODEL_RUNS_PER_DAY_PER_CLIENT": "5",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("LLM_TEXT_GPU_WORKER_ENVIRONMENT", raising=False)
    with pytest.raises(ValueError, match="LLM_TEXT_GPU_WORKER_ENVIRONMENT"):
        Settings.from_environment()

    monkeypatch.setenv("LLM_TEXT_GPU_WORKER_ENVIRONMENT", "ornith-private")
    assert Settings.from_environment().gpu_worker_environment == "ornith-private"


def test_gpu_claim_fingerprint_idempotency_and_completion(gpu):
    client, store, calls = gpu
    request = payload()
    assert client.get("/v1/models").status_code == 200
    assert client.get("/health").json()["component"] == "gpu_gateway"
    metrics = client.get("/v1/ops/metrics",
                         headers={"Authorization": f"Bearer {OWNER}"})
    assert metrics.status_code == 200
    assert metrics.json()["mock_only"] is False
    assert calls == []
    created = post(client, request)
    assert created.status_code == 202, created.text
    assert created.json()["status"] == "dispatching"
    assert created.json()["mock"] is False
    assert len(calls) == 1
    assert post(client, request).status_code == 200
    assert len(calls) == 1
    assert post(client, payload()).status_code == 202

    run_id, claim, normalized = calls[0]
    assert store.verify_gpu_claim(run_id, claim, normalized)
    assert not store.verify_gpu_claim(run_id, str(uuid4()), normalized)
    changed = {**normalized, "messages": [{"role": "user", "content": "different"}]}
    assert not store.verify_gpu_claim(run_id, claim, changed)

    with store.session_factory() as session:
        run = session.get(Run, run_id)
        job = session.get(Job, created.json()["job_id"])
        assert "synthetic-private-input-sentinel" not in str(run.__dict__)
        assert "synthetic-private-input-sentinel" not in str(job.__dict__)

    result = {"type": "text", "text": "READY"}
    metrics = {"mock": False, "input_tokens": 12, "output_tokens": 2}
    assert execute_fenced_gpu_run(store, run_id, claim, normalized,
                                  lambda _: (result, metrics))
    assert not execute_fenced_gpu_run(
        store, run_id, claim, normalized,
        lambda _: pytest.fail("Duplicate GPU inference"))
    found = client.get(f'/v1/jobs/{created.json()["job_id"]}',
                       headers={"Authorization": f"Bearer {OWNER}"})
    assert found.json()["status"] == "completed"
    assert found.json()["mock"] is False
    assert found.json()["result"]["text"] == "READY"


def test_gpu_failure_is_uncertain_and_not_replayed(gpu):
    client, store, calls = gpu
    body = payload()
    created = post(client, body).json()
    run_id, claim, normalized = calls[0]
    def fail(_payload):
        raise RuntimeError("Simulated provider timeout")
    assert not execute_fenced_gpu_run(store, run_id, claim, normalized, fail)
    assert store.get("owner", created["job_id"])["status"] == "execution_uncertain"
    assert not execute_fenced_gpu_run(
        store, run_id, claim, normalized,
        lambda _: pytest.fail("Never execute uncertain run again"))
    assert post(client, body).status_code == 200
    assert len(calls) == 1
    response = client.post(
        f'/v1/jobs/{created["job_id"]}/runs/{run_id}/retry',
        headers={"Authorization": f"Bearer {OWNER}"})
    assert response.status_code == 409


@pytest.mark.parametrize("change", [
    {"model": "nanbeige4_3_33b"},
    {"purpose": "report_narration"},
    {"model_config": {"max_output_tokens": 0}},
    {"response_format": {"type": "json_schema", "schema_id": "finance_query_plan_v1"}},
])
def test_unqualified_gpu_inputs_rejected_before_quota_or_modal(gpu, change):
    client, store, calls = gpu
    body = {**payload(), **change}
    assert post(client, body).status_code == 422
    assert calls == []
    with store.session_factory() as session:
        from sqlalchemy import select, func
        assert session.scalar(select(func.count()).select_from(Job)) == 0


def test_gpu_rejects_multimodel_benchmark(gpu):
    client, _, calls = gpu
    body = {
        "request_id": str(uuid4()), "purpose": "comparison",
        "models": ["ornith_1_5_35b_a3b", "nanbeige4_3_33b"],
        "messages": [{"role": "user", "content": "synthetic"}],
        "opt_in": True, "max_gpu_seconds": 120,
    }
    response = client.post("/v1/jobs/benchmarks",
                           headers={"Authorization": f"Bearer {OWNER}"}, json=body)
    assert response.status_code == 422
    assert not calls


def test_gpu_claim_is_exclusive_across_parallel_starters(gpu):
    from concurrent.futures import ThreadPoolExecutor
    client, store, calls = gpu
    assert post(client, payload()).status_code == 202
    run_id, token, _ = calls[0]
    with ThreadPoolExecutor(max_workers=8) as pool:
        started = list(pool.map(lambda _: store.start_run(run_id, token), range(16)))
    assert sum(started) == 1
    assert store.mark_run(
        run_id, token, status="execution_uncertain",
        error_code="TEST_PROVIDER_OUTCOME_UNKNOWN")
    assert not store.start_run(run_id, token)


def test_remote_spawn_error_keeps_gpu_capacity_and_never_spawns_twice(gpu, monkeypatch):
    client, store, calls = gpu
    import modal
    def unavailable(*_args, **_kwargs):
        raise RuntimeError("Indeterminate Modal spawn")
    monkeypatch.setattr(modal.Function, "from_name", unavailable)
    request = payload()
    first = post(client, request)
    assert first.status_code == 202
    assert first.json()["status"] == "dispatch_uncertain"
    assert post(client, request).status_code == 200
    assert post(client, payload()).status_code == 202
    assert calls == []


def test_gpu_worker_rejects_unpinned_or_tampered_model_revision(gpu):
    client, store, calls = gpu
    assert post(client, payload()).status_code == 202
    run_id, token, body = calls[0]
    with store.session_factory() as session:
        run = session.get(Run, run_id)
        assert run.model_revision == "12393612fd4f730ff5aadc23e9b8f9648aa49ceb"
        run.model_revision = "unexpected-drift"
        session.commit()
    assert not store.verify_gpu_claim(run_id, token, body)
    assert not execute_fenced_gpu_run(
        store, run_id, token, body,
        lambda _: pytest.fail("Do not run an unpinned GPU revision"))


# Comparison-first API acceptance uses only synthetic provider responses.
PRIMARY = {
    "qwen3p8_flash_next": ("multi-model-llm-text-qwen", "llm_text_qwen_gpu_worker"),
    "ornith_1_5_35b_a3b": ("multi-model-llm-text-ornith", "llm_text_ornith_gpu_worker"),
    "nanbeige4_3_33b": ("multi-model-llm-text-nanbeige", "llm_text_nanbeige_gpu_worker"),
    "muse_glimmer_30b": ("multi-model-llm-text-muse", "llm_text_muse_gpu_worker"),
}


@pytest.fixture
def comparison(monkeypatch, request):
    from threading import Barrier, Lock
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    overrides = getattr(request, "param", ())
    settings = Settings(owner_token=OWNER, mode="modal", enabled_models=tuple(PRIMARY),
                        gpu_worker_environment="comparison-fixture",
                        worker_environment_overrides=overrides)
    store = JobStore(make_session_factory(engine), settings)
    calls = []
    lock = Lock()
    barrier = Barrier(4, timeout=15)
    failures = set()
    monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)

    def from_name(app, function, *, environment_name):
        model = next(key for key, route in PRIMARY.items() if route == (app, function))
        assert environment_name == dict(overrides).get(model, "comparison-fixture")
        def spawn(run_id, token, body):
            assert body["model"] == model
            with lock:
                calls.append((model, run_id, token, body))
                number = len(calls)
            if number <= 4:
                barrier.wait()
            if model in failures:
                raise RuntimeError("synthetic provider acknowledgement lost")
            assert execute_fenced_gpu_run(
                store, run_id, token, body,
                lambda request: ({"type": "text", "text": "fixture-answer:" + model},
                                 {"mock": False, "input_tokens": 9,
                                  "output_tokens": 4, "latency_ms": number}),
                expected_model_id=model)
            return SimpleNamespace(object_id="fixture-" + run_id)
        return SimpleNamespace(spawn=spawn)
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        Function=SimpleNamespace(from_name=from_name)))
    with TestClient(create_api(settings, store=store)) as client:
        yield client, store, calls, failures
    engine.dispose()


LEGACY_ENVIRONMENTS = (
    ("qwen3p8_flash_next", "fixture-qwen-environment"),
    ("ornith_1_5_35b_a3b", "fixture-ornith-environment"),
    ("nanbeige4_3_33b", "fixture-nanbeige-environment"),
    ("muse_glimmer_30b", "fixture-muse-environment"),
)


@pytest.mark.parametrize("comparison", [(), LEGACY_ENVIRONMENTS],
                         indirect=True, ids=["one-environment", "existing-environments"])
def test_four_model_parallel_chat_and_independent_history(comparison):
    from concurrent.futures import ThreadPoolExecutor
    client, store, calls, _ = comparison
    auth = {"Authorization": f"Bearer {OWNER}"}
    assert client.get("/health").json()["mode"] == "modal"
    assert {x["model_id"] for x in client.get("/v1/models").json()["models"]} == set(PRIMARY)
    assert calls == []
    prompt = "Explain Rails N+1 queries."
    bodies = {model: {"model": model, "messages": [{"role": "user", "content": prompt}],
                      "temperature": 0, "max_tokens": 64} for model in PRIMARY}
    keys = {model: "comparison-" + model for model in PRIMARY}
    def send(model):
        return client.post("/v1/chat/completions", json=bodies[model],
                           headers={**auth, "Idempotency-Key": keys[model]})
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = dict(zip(PRIMARY, pool.map(send, PRIMARY)))
    assert len(calls) == 4
    assert len({row[1] for row in calls}) == 4
    assert len({row[2] for row in calls}) == 4
    for model, response in responses.items():
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["model"] == model
        assert data["choices"][0]["message"]["content"] == "fixture-answer:" + model
        assert data["usage"]["completion_tokens"] == 4
        job = client.get(response.headers["Location"], headers=auth).json()
        assert job["mock"] is False and job["status"] == "completed"
        assert job["model_used"] == model
        assert job["metrics"]["latency_ms"] > 0
        route = store.route_for_run(job["runs"][0]["run_id"])
        assert (route.worker_app, route.worker_function) == PRIMARY[model]
        assert route.worker_environment == dict(store.settings.worker_environment_overrides).get(
            model, "comparison-fixture")
        assert send(model).status_code == 200
    assert len(calls) == 4
    first, second = tuple(PRIMARY)[:2]
    assert client.post("/v1/chat/completions", json=bodies[second],
                       headers={**auth, "Idempotency-Key": keys[first]}).status_code == 409
    assert len(calls) == 4
    # Each continuation contains only its own actual assistant fixture result.
    for model, response in responses.items():
        previous = response.json()["choices"][0]["message"]
        body = {**bodies[model], "messages": [*bodies[model]["messages"], previous,
                    {"role": "user", "content": "Give an example."}]}
        follow = client.post("/v1/chat/completions", json=body,
                             headers={**auth, "Idempotency-Key": keys[model] + "-turn2"})
        assert follow.status_code == 200, follow.text
        assert calls[-1][3]["messages"][1]["content"] == "fixture-answer:" + model
    assert len(calls) == 8

    # A new gateway with a narrower allowlist can read and replay old results.
    restricted = Settings(owner_token=OWNER, mode="modal", enabled_models=(first,),
                          gpu_worker_environment="comparison-fixture")
    restricted_store = JobStore(store.session_factory, restricted)
    with TestClient(create_api(restricted, store=restricted_store)) as other:
        assert other.get(responses[second].headers["Location"], headers=auth).status_code == 200
        assert other.post("/v1/chat/completions", json=bodies[second],
                          headers={**auth, "Idempotency-Key": keys[second]}).status_code == 200
        assert other.post("/v1/chat/completions", json=bodies[second],
                          headers={**auth, "Idempotency-Key": "new-disabled-request"}).status_code == 422
    assert len(calls) == 8


def test_four_model_parallel_failure_isolation(comparison):
    from concurrent.futures import ThreadPoolExecutor
    client, store, calls, failures = comparison
    failed = "muse_glimmer_30b"
    failures.add(failed)
    def send(model):
        body = {**payload(), "model": model}
        return post(client, body)
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = dict(zip(PRIMARY, pool.map(send, PRIMARY)))
    assert len(calls) == 4
    for model, response in responses.items():
        assert response.status_code == 202
        job = response.json()
        run_id = job["runs"][0]["run_id"]
        assert job["model_used"] == model
        assert job["status"] == ("dispatch_uncertain" if model == failed else "completed")
        assert not store.mock_dispatch_run(run_id, expected_job_id=job["job_id"])
        assert not store.queued_recovery_eligible(job["job_id"], run_id)
    assert len(calls) == 4


def test_modal_allowlist_strict():
    for enabled in ((), ("unknown",), ("ornith_1_5_35b_a3b_q8",),
                    ("qwen3p8_flash_next", "qwen3p8_flash_next"), ("finance_assistant",)):
        with pytest.raises(ValueError):
            Settings(owner_token=OWNER, mode="modal", enabled_models=enabled,
                     gpu_worker_environment="comparison-fixture")
    assert Settings(owner_token=OWNER).mode == "mock"


def test_gpu_and_unknown_legacy_runs_cannot_be_cpu_recovered(comparison):
    from dataclasses import replace
    from datetime import timedelta
    from multi_model_llm_text_ai_inference.database import utcnow
    from multi_model_llm_text_ai_inference.jobs import RetryNotAllowed
    from multi_model_llm_text_ai_inference.schemas import GenerationRequest
    _, gpu_store, calls, _ = comparison
    model = "qwen3p8_flash_next"
    cpu = JobStore(gpu_store.session_factory, Settings(owner_token=OWNER))
    operator = JobStore(gpu_store.session_factory, None)

    def queued():
        body = GenerationRequest.model_validate({**payload(), "model": model}).model_dump(
            mode="json", by_alias=True)
        job, created = gpu_store.submit(client_id="owner", request_id=body["request_id"],
                                       idempotency_key=None, payload=body, models=[model],
                                       kind="generation")
        assert created
        run_id = job["runs"][0]["run_id"]
        with gpu_store.session_factory() as session:
            session.get(Job, job["job_id"]).updated_at = utcnow() - timedelta(hours=1)
            session.commit()
        return job, run_id, body

    job, run_id, body = queued()
    route = gpu_store.route_for_run(run_id)
    assert route is not None
    assert not gpu_store.claim_run(run_id, expected_route=replace(route, worker_environment="wrong"))
    assert not cpu.claim_run(run_id)
    assert not operator.queued_recovery_eligible(job["job_id"], run_id)
    assert not operator.mock_dispatch_run(run_id, expected_job_id=job["job_id"],
                                          minimum_age_seconds=60)
    assert not cpu.mock_dispatch_run(run_id, expected_job_id=job["job_id"])
    token = gpu_store.claim_run(run_id, expected_route=route)
    assert token
    assert gpu_store.verify_gpu_claim(run_id, token, body, expected_model_id=model)
    assert not gpu_store.verify_gpu_claim(run_id, token, body,
                                          expected_model_id="muse_glimmer_30b")
    assert not operator.start_run(run_id, token, expected_mode="modal-cpu-mock")
    with gpu_store.session_factory() as session:
        session.get(Run, run_id).worker_app = "wrong-worker"
        session.commit()
    assert not gpu_store.verify_gpu_claim(run_id, token, body, expected_model_id=model)
    assert not gpu_store.start_run(run_id, token, expected_route=route)
    assert not execute_fenced_gpu_run(
        gpu_store, run_id, token, body, lambda _: pytest.fail("must not infer"),
        expected_model_id=model)

    old, legacy_run, _ = queued()
    with gpu_store.session_factory() as session:
        run = session.get(Run, legacy_run)
        run.execution_mode = run.worker_environment = run.worker_app = run.worker_function = None
        session.commit()
    assert cpu.get("owner", old["job_id"])["mock"] is None
    assert not operator.queued_recovery_eligible(old["job_id"], legacy_run)
    assert not operator.mock_dispatch_run(legacy_run, expected_job_id=old["job_id"],
                                          minimum_age_seconds=60)
    assert not cpu.claim_run(legacy_run)
    with gpu_store.session_factory() as session:
        session.get(Run, legacy_run).status = "failed"
        session.get(Job, old["job_id"]).status = "failed"
        session.commit()
    with pytest.raises(RetryNotAllowed):
        cpu.retry_failed("owner", old["job_id"], legacy_run)
    assert not calls


@pytest.mark.parametrize("raw", [
    "[]", "null", "not-json", '{"qwen3p8_flash_next":"a","qwen3p8_flash_next":"b"}',
    '{"unknown":"env"}', '{"finance_assistant":"env"}',
    '{"ornith_1_5_35b_a3b_q8":"env"}', '{"muse_glimmer_30b":"env"}',
    '{"qwen3p8_flash_next":null}', '{"qwen3p8_flash_next":12}',
    '{"qwen3p8_flash_next":" "}', '{"qwen3p8_flash_next":"../../other"}',
    '{"qwen3p8_flash_next":""}',
])
def test_worker_environment_override_invalid_json_fails_closed(monkeypatch, raw):
    monkeypatch.setenv("LLM_TEXT_MODE", "modal")
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", OWNER)
    monkeypatch.setenv("LLM_TEXT_ENABLED_MODELS", "qwen3p8_flash_next")
    monkeypatch.setenv("LLM_TEXT_GPU_WORKER_ENVIRONMENT", "shared")
    monkeypatch.setenv("LLM_TEXT_GPU_WORKER_ENVIRONMENTS_JSON", raw)
    with pytest.raises(ValueError):
        Settings.from_environment()


def test_optional_worker_environment_overrides_from_environment(monkeypatch):
    import json
    monkeypatch.setenv("LLM_TEXT_MODE", "modal")
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", OWNER)
    monkeypatch.setenv("LLM_TEXT_ENABLED_MODELS", ",".join(PRIMARY))
    monkeypatch.setenv("LLM_TEXT_GPU_WORKER_ENVIRONMENT", "shared")
    monkeypatch.setenv("LLM_TEXT_GPU_WORKER_ENVIRONMENTS_JSON",
                       json.dumps(dict(LEGACY_ENVIRONMENTS[:2])))
    settings = Settings.from_environment()
    assert settings.resolve_route("qwen3p8_flash_next").worker_environment == LEGACY_ENVIRONMENTS[0][1]
    assert settings.resolve_route("finance_assistant").worker_environment == LEGACY_ENVIRONMENTS[1][1]
    assert settings.resolve_route("muse_glimmer_30b").worker_environment == "shared"
    assert isinstance(settings.worker_environment_overrides, tuple)
    monkeypatch.setenv("LLM_TEXT_MODE", "mock")
    with pytest.raises(ValueError):
        Settings.from_environment()
    monkeypatch.delenv("LLM_TEXT_GPU_WORKER_ENVIRONMENTS_JSON")
    assert Settings.from_environment().mode == "mock"


@pytest.mark.parametrize("identity,provider_environment,accepted", [
    (("ornith-private", GPU_APP_NAME, GPU_WORKER_NAME), None, True),
    (("ornith-private", GPU_APP_NAME, GPU_WORKER_NAME), "ornith-private", True),
    ((None, GPU_APP_NAME, GPU_WORKER_NAME), None, False),
    (("", GPU_APP_NAME, GPU_WORKER_NAME), None, False),
    (("wrong-env", GPU_APP_NAME, GPU_WORKER_NAME), None, False),
    (("ornith-private", "wrong-app", GPU_WORKER_NAME), None, False),
    (("ornith-private", GPU_APP_NAME, "wrong-function"), None, False),
    (("ornith-private", GPU_APP_NAME, GPU_WORKER_NAME), "wrong-env", False),
])
def test_hosted_gpu_worker_requires_bound_identity(gpu, monkeypatch, identity,
                                                  provider_environment, accepted):
    from multi_model_llm_text_ai_inference.gpu_stage import execute_fenced_gpu_run_hosted
    client, store, calls = gpu
    if provider_environment is None:
        monkeypatch.delenv("MODAL_ENVIRONMENT", raising=False)
    else:
        monkeypatch.setenv("MODAL_ENVIRONMENT", provider_environment)
    created = post(client, payload()).json()
    run_id, token, normalized = calls[0]
    invoked = []

    def infer(_):
        invoked.append(True)
        return {"type": "text", "text": "READY"}, {"mock": False}

    env, app, function = identity
    assert execute_fenced_gpu_run_hosted(
        store, run_id, token, normalized, infer,
        expected_model_id="ornith_1_5_35b_a3b", expected_worker_app=app,
        expected_worker_function=function, expected_worker_environment=env,
    ) is accepted
    assert bool(invoked) is accepted
    if not accepted:
        assert store.get("owner", created["job_id"])["status"] == "dispatching"


def test_all_gpu_entrypoints_require_hosted_identity():
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    paths = sorted(root.glob("modal_gpu_*.py"))
    assert len(paths) == 4
    for path in paths:
        tree = ast.parse(path.read_text())
        [env] = [kw.value for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and ast.unparse(node.func) == "app.function"
                 for kw in node.keywords if kw.arg == "env"]
        assert isinstance(env, ast.Call) and ast.unparse(env.func) == "worker_environment", path
        expected = ast.parse('modal_config.get("environment") or ""', mode="eval").body
        assert len(env.args) == 2 and ast.dump(env.args[1]) == ast.dump(expected), path
        if path.name == "modal_gpu_nanbeige.py":
            [call] = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                      and ast.unparse(node.func) == "container.worker.run"]
            keywords = {kw.arg: ast.unparse(kw.value) for kw in call.keywords}
            assert keywords == {"app": "APP_NAME", "function": "WORKER_NAME",
                                "environment": "environment"}
            native = root / "src/multi_model_llm_text_ai_inference/native_worker.py"
            [call] = [node for node in ast.walk(ast.parse(native.read_text()))
                      if isinstance(node, ast.Call)
                      and any(isinstance(arg, ast.Name) and arg.id == "execute_fenced_gpu_run_hosted"
                              for arg in node.args)]
            keywords = {kw.arg: ast.unparse(kw.value) for kw in call.keywords}
            assert keywords == {"expected_model_id": "self.model_id", "expected_worker_app": "app",
                                "expected_worker_function": "function",
                                "expected_worker_environment": "environment"}
            continue
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name)
                 and node.func.id.startswith("execute_fenced_gpu_run")]
        assert len(calls) == 1, path
        call = calls[0]
        assert call.func.id == "execute_fenced_gpu_run_hosted", path
        keywords = {kw.arg: ast.unparse(kw.value) for kw in call.keywords}
        assert keywords["expected_model_id"] == "MODEL_ID", path
        assert keywords["expected_worker_app"] == "APP_NAME", path
        assert keywords["expected_worker_function"] == "WORKER_NAME", path
        assert keywords["expected_worker_environment"] == "os.getenv('LLM_TEXT_WORKER_ENVIRONMENT')", path
