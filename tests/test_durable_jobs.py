"""Durable CPU-only transitions. No remote calls, GPU or real model output."""
from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest

from multi_model_llm_text_ai_inference.config import Settings
from multi_model_llm_text_ai_inference.database import Base, Job, Run, make_engine, make_session_factory, utcnow
from multi_model_llm_text_ai_inference.jobs import JobStore, RetryNotAllowed


def make_store(**settings_overrides):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    settings = Settings(owner_token="owner-private-example-012345678901", **settings_overrides)
    return JobStore(make_session_factory(engine), settings)


def submit(store, *, client_id="owner", models=None):
    models = models or ["ornith_1_5_35b_a3b"]
    payload = {
        "purpose": "general_chat", "model": models[0],
        "models": models if len(models) > 1 else [],
        "messages": [{"role": "user", "content": "A redacted private question"}],
        "model_config": {}, "response_format": {"type": "text", "schema_id": None},
        "context": None,
    }
    return store.submit(client_id=client_id, request_id=str(uuid4()),
                        idempotency_key=None, payload=payload, models=models,
                        kind="generation" if len(models) == 1 else "benchmark")[0]


def test_claim_and_completion_are_fenced_by_exact_token():
    store = make_store()
    created = submit(store)
    run_id = created["runs"][0]["run_id"]
    token = store.claim_run(run_id)
    assert token and store.claim_run(run_id) is None
    assert not store.start_run(run_id, str(uuid4()))
    assert store.start_run(run_id, token)
    assert not store.finish_run(run_id, str(uuid4()), {"secret": "bad"}, {})
    assert store.finish_run(run_id, token, {"type": "mock"}, {"input_tokens": None})
    assert not store.finish_run(run_id, token, {}, {})
    assert store.get("owner", created["job_id"])["status"] == "completed"


def test_stale_reconciliation_never_retries_and_late_completion_allowed():
    store = make_store()
    job = submit(store)
    run_id = job["runs"][0]["run_id"]
    token = store.claim_run(run_id)
    with store.session_factory() as session:
        run = session.get(Run, run_id)
        run.dispatch_claimed_at = utcnow() - timedelta(minutes=40)
        session.commit()
    assert store.reconcile_stale(apply=False) == 1
    assert store.get("owner", job["job_id"])["runs"][0]["status"] == "dispatching"
    assert store.reconcile_stale(apply=True) == 1
    assert store.get("owner", job["job_id"])["status"] == "dispatch_uncertain"
    assert store.claim_run(run_id) is None
    with pytest.raises(RetryNotAllowed):
        store.retry_failed("owner", job["job_id"], run_id)
    assert store.start_run(run_id, token)
    with store.session_factory() as session:
        run = session.get(Run, run_id)
        run.started_at = utcnow() - timedelta(hours=2)
        session.commit()
    assert store.reconcile_stale(apply=True) == 1
    assert store.get("owner", job["job_id"])["status"] == "execution_uncertain"
    assert store.finish_run(run_id, token, {"type": "mock"}, {})
    assert store.get("owner", job["job_id"])["status"] == "completed"


def test_retry_only_latest_definitively_failed_attempt():
    store = make_store(max_retry_attempts=2)
    job = submit(store)
    first = job["runs"][0]["run_id"]
    token = store.claim_run(first)
    assert store.start_run(first, token)
    assert store.mark_run(first, token, status="failed", error_code="CONFIRMED_MOCK_FAILURE")
    retry = store.retry_failed("owner", job["job_id"], first)
    assert retry["status"] == "queued"
    assert len(retry["runs"]) == 2 and retry["runs"][1]["attempt"] == 2
    with pytest.raises(RetryNotAllowed):
        store.retry_failed("owner", job["job_id"], first)
    store.mock_dispatch(job["job_id"])
    assert store.get("owner", job["job_id"])["status"] == "completed"


def test_legacy_retry_attempt_setting_does_not_limit_confirmed_failed_cpu_retries():
    """Legacy attempt-count settings cannot silently reinstate CPU retry ceilings."""
    store = make_store(max_retry_attempts=1)
    job = submit(store)
    for attempt in (1, 2, 3):
        latest = max(store.get("owner", job["job_id"])["runs"], key=lambda r: r["attempt"])
        assert latest["attempt"] == attempt
        run_id = latest["run_id"]
        claim = store.claim_run(run_id)
        assert claim and store.start_run(run_id, claim)
        assert store.mark_run(run_id, claim, status="failed",
                              error_code="CONFIRMED_CPU_MOCK_FAILURE")
        if attempt != 3:
            resumed = store.retry_failed("owner", job["job_id"], run_id)
            assert any(r["attempt"] == attempt + 1 for r in resumed["runs"])


def test_legacy_daily_job_and_model_run_settings_do_not_limit_admission():
    """Legacy daily settings do not impose usage ceilings."""
    store = make_store(max_jobs_per_day_per_client=1)
    first, second = submit(store), submit(store)
    assert first["job_id"] != second["job_id"]
    other = make_store(max_model_runs_per_day_per_client=1)
    together = submit(other, models=["ornith_1_5_35b_a3b", "nanbeige4_3_33b"])
    assert len(together["runs"]) == 2
    assert submit(other)["status"] == "queued"

def test_legacy_pending_capacity_setting_does_not_restrict_clients():
    """Legacy pending-capacity settings do not prevent concurrent clients."""
    store = make_store(max_pending_runs_per_model=1)
    a = submit(store, client_id="client_a")
    b = submit(store, client_id="client_b")
    assert a["job_id"] != b["job_id"]
    assert store.get("client_a", a["job_id"]) is not None
    assert store.get("client_b", b["job_id"]) is not None

def test_legacy_poll_quota_setting_does_not_limit_authenticated_polling():
    store = make_store(max_job_polls_per_minute_per_client=2)
    job = submit(store)
    for _ in range(12):
        assert store.get("owner", job["job_id"], poll=True)["job_id"] == job["job_id"]
        assert store.by_request("owner", job["request_id"], poll=True)["job_id"] == job["job_id"]

def test_terminal_retention_purge_only_operator_apply():
    store = make_store()
    job = submit(store)
    store.mock_dispatch(job["job_id"])
    with store.session_factory() as session:
        record = session.get(Job, job["job_id"])
        record.updated_at = utcnow() - timedelta(days=120)
        session.commit()
    assert store.purge_terminal(days=90) == 1
    assert store.get("owner", job["job_id"]) is not None
    assert store.purge_terminal(days=90, apply=True) == 1
    assert store.get("owner", job["job_id"]) is None



def test_manual_recovery_only_claims_aged_proven_unclaimed_run():
    store = make_store(max_pending_runs_per_model=1)
    job = submit(store, client_id="first")
    job_id, run_id = job["job_id"], job["runs"][0]["run_id"]
    other = submit(store, client_id="second")
    assert other["status"] == "queued"
    assert not store.queued_recovery_eligible(job_id, run_id)
    assert not store.mock_dispatch_run(run_id, expected_job_id=job_id,
                                       minimum_age_seconds=300)
    with store.session_factory() as session:
        record = session.get(Job, job_id)
        record.updated_at = utcnow() - timedelta(minutes=7)
        session.commit()
    assert store.queued_recovery_eligible(job_id, run_id)
    assert not store.queued_recovery_eligible(str(uuid4()), run_id)
    assert not store.mock_dispatch_run(run_id, expected_job_id=str(uuid4()),
                                       minimum_age_seconds=300)
    assert store.note_unclaimed_dispatch_failure(job_id) == 1
    assert store.get("first", job_id)["runs"][0]["error_code"] == "CPU_DISPATCH_NOT_CLAIMED"
    assert store.mock_dispatch_run(run_id, expected_job_id=job_id,
                                   minimum_age_seconds=300)
    assert store.get("first", job_id)["status"] == "completed"
    assert store.get("first", job_id)["runs"][0]["error_code"] is None
    assert not store.queued_recovery_eligible(job_id, run_id)
    assert not store.mock_dispatch_run(run_id, expected_job_id=job_id,
                                       minimum_age_seconds=300)
    assert submit(store, client_id="second")["status"] == "queued"


def test_manual_recovery_never_reclaims_claimed_or_uncertain_runs():
    store = make_store()
    job = submit(store)
    job_id, run_id = job["job_id"], job["runs"][0]["run_id"]
    with store.session_factory() as session:
        session.get(Job, job_id).updated_at = utcnow() - timedelta(minutes=7)
        session.commit()
    token = store.claim_run(run_id)
    assert token
    assert store.note_unclaimed_dispatch_failure(job_id) == 0
    assert not store.queued_recovery_eligible(job_id, run_id)
    assert not store.mock_dispatch_run(run_id, expected_job_id=job_id,
                                       minimum_age_seconds=300)
    assert store.mark_run(run_id, token, status="dispatch_uncertain",
                          error_code="PROVIDER_ACK_UNKNOWN")
    assert not store.queued_recovery_eligible(job_id, run_id)
    assert store.start_run(run_id, token)
    assert store.mark_run(run_id, token, status="execution_uncertain",
                          error_code="PROVIDER_OUTCOME_UNKNOWN")
    assert not store.queued_recovery_eligible(job_id, run_id)
    assert not store.mock_dispatch_run(run_id, expected_job_id=job_id,
                                       minimum_age_seconds=300)
    with pytest.raises(RetryNotAllowed):
        store.retry_failed("owner", job_id, run_id)
    with pytest.raises(ValueError):
        store.queued_recovery_eligible(job_id, run_id, minimum_age_seconds=1)


def test_manual_recovery_atomic_claim_is_single_winner_across_threads():
    from concurrent.futures import ThreadPoolExecutor

    store = make_store()
    job = submit(store)
    job_id, run_id = job["job_id"], job["runs"][0]["run_id"]
    with store.session_factory() as session:
        session.get(Job, job_id).updated_at = utcnow() - timedelta(minutes=7)
        session.commit()
    with ThreadPoolExecutor(max_workers=12) as pool:
        decisions = list(pool.map(lambda _: store.mock_dispatch_run(
            run_id, expected_job_id=job_id, minimum_age_seconds=300,
        ), range(24)))
    assert sum(decisions) == 1
    assert store.get("owner", job_id)["status"] == "completed"


def test_http_dispatcher_exception_is_marked_but_never_automatically_replayed():
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from multi_model_llm_text_ai_inference.api import create_api

    store = make_store(max_pending_runs_per_model=1)
    app = create_api(store.settings, store=store)
    body = {"request_id": str(uuid4()), "purpose": "general_chat",
            "model": "ornith_1_5_35b_a3b",
            "messages": [{"role": "user", "content": "Safe CPU-only fault fixture"}]}
    token = store.settings.owner_token
    headers = {"Authorization": "Bearer " + token,
               "Idempotency-Key": "manual-recovery-20261117"}
    with TestClient(app) as client, patch(
        "multi_model_llm_text_ai_inference.api.dispatch",
        side_effect=RuntimeError("injected before-claim dispatcher failure"),
    ) as dispatcher:
        first = client.post("/v1/jobs/generations", json=body, headers=headers)
        assert first.status_code == 202
        assert first.json()["status"] == "queued"
        assert first.json()["runs"][0]["error_code"] == "CPU_DISPATCH_NOT_CLAIMED"
        replay = client.post("/v1/jobs/generations", json=body, headers=headers)
        assert replay.status_code == 200
        assert replay.json()["status"] == "queued"
        assert dispatcher.call_count == 1
    job_id = first.json()["job_id"]
    run_id = first.json()["runs"][0]["run_id"]
    with store.session_factory() as session:
        session.get(Job, job_id).updated_at = utcnow() - timedelta(minutes=7)
        session.commit()
    assert store.mock_dispatch_run(run_id, expected_job_id=job_id,
                                   minimum_age_seconds=300)
    assert store.get("owner", job_id)["status"] == "completed"
    with TestClient(app) as client:
        replay = client.post("/v1/jobs/generations", json=body, headers=headers)
        assert replay.status_code == 200 and replay.json()["status"] == "completed"


def test_confirmed_failure_retry_dispatch_exception_still_recoverable():
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from multi_model_llm_text_ai_inference.api import create_api

    store = make_store(max_retry_attempts=2)
    original = submit(store)
    job_id = original["job_id"]
    first_run = original["runs"][0]["run_id"]
    token = store.claim_run(first_run)
    assert store.start_run(first_run, token)
    assert store.mark_run(first_run, token, status="failed",
                          error_code="CONFIRMED_CPU_FIXTURE_FAILURE")
    app = create_api(store.settings, store=store)
    with TestClient(app) as client, patch(
        "multi_model_llm_text_ai_inference.api.dispatch",
        side_effect=RuntimeError("simulated retry dispatch failure before claim"),
    ):
        response = client.post(
            "/v1/jobs/" + job_id + "/runs/" + first_run + "/retry",
            headers={"Authorization": "Bearer " + store.settings.owner_token},
        )
        assert response.status_code == 202
        runs = response.json()["runs"]
        assert len(runs) == 2
        assert runs[0]["status"] == "failed"
        assert runs[1]["status"] == "queued"
        assert runs[1]["error_code"] == "CPU_DISPATCH_NOT_CLAIMED"
    with store.session_factory() as session:
        session.get(Job, job_id).updated_at = utcnow() - timedelta(minutes=7)
        session.commit()
    assert store.mock_dispatch_run(runs[1]["run_id"], expected_job_id=job_id,
                                   minimum_age_seconds=300)
    assert store.get("owner", job_id)["status"] == "completed"


def test_operator_quota_window_purge_is_bounded_and_never_automatic():
    from multi_model_llm_text_ai_inference.database import UsageWindow
    from sqlalchemy import func, select

    store = make_store()
    current_bucket = int(utcnow().timestamp()) // 86400 * 86400
    fixtures = [
        ("old-1", current_bucket - 12 * 86400),
        ("old-2", current_bucket - 11 * 86400),
        ("old-3", current_bucket - 10 * 86400),
        ("recent", current_bucket - 86400),
        ("active", current_bucket),
    ]
    with store.session_factory() as session:
        session.add_all([UsageWindow(client_id=key, scope="jobs_per_day",
                                      bucket_start=bucket, used=1)
                         for key, bucket in fixtures])
        session.commit()

    def count():
        with store.session_factory() as session:
            return session.scalar(select(func.count()).select_from(UsageWindow))

    assert count() == 5
    assert store.purge_expired_quota_windows(days=7, limit=2) == 2
    assert count() == 5  # dry-run MUST NOT mutate records
    assert store.purge_expired_quota_windows(days=7, limit=2, apply=True) == 2
    assert count() == 3
    assert store.purge_expired_quota_windows(days=7, limit=2, apply=True) == 1
    assert count() == 2
    assert store.purge_expired_quota_windows(days=7, apply=True) == 0
    assert count() == 2  # Yesterday's day bucket and today's remain intact.


@pytest.mark.parametrize("days, limit", [(0, 1), (1, 1), (3651, 1),
                                         (7, 0), (7, 10001),
                                         (7.0, 100), (7, 1.5)])
def test_operator_quota_window_purge_rejects_unsafe_bounds(days, limit):
    store = make_store()
    with pytest.raises(ValueError, match="Quota-window"):
        store.purge_expired_quota_windows(days=days, limit=limit, apply=True)


def test_retry_failed_parent_ignores_legacy_outstanding_quota():
    """Confirmed CPU failures may be retried despite other pending jobs."""
    store = make_store(max_outstanding_jobs_per_client=1)
    first = submit(store)
    failed_run = first["runs"][0]["run_id"]
    token = store.claim_run(failed_run)
    assert token and store.start_run(failed_run, token)
    assert store.mark_run(failed_run, token, status="failed", error_code="CPU_TEST_FAILURE")
    waiting = submit(store)
    assert waiting["status"] == "queued"
    accepted = store.retry_failed("owner", first["job_id"], failed_run)
    assert accepted["status"] == "queued" and len(accepted["runs"]) == 2
    store.mock_dispatch(waiting["job_id"])
    store.mock_dispatch(first["job_id"])
    assert store.get("owner", first["job_id"])["status"] == "completed"

def test_retry_with_already_active_parent_does_not_double_count_parent():
    store = make_store(max_outstanding_jobs_per_client=1)
    parent = submit(store, models=["ornith_1_5_35b_a3b", "nanbeige4_3_33b"])
    failed_run = parent["runs"][0]["run_id"]
    token = store.claim_run(failed_run)
    assert token and store.start_run(failed_run, token)
    assert store.mark_run(failed_run, token, status="failed", error_code="CPU_TEST_FAILURE")
    assert store.get("owner", parent["job_id"])["status"] == "queued"
    retried = store.retry_failed("owner", parent["job_id"], failed_run)
    assert retried["status"] == "queued" and len(retried["runs"]) == 3
    store.mock_dispatch(parent["job_id"])
    assert store.get("owner", parent["job_id"])["status"] == "completed"


@pytest.mark.parametrize("legacy_row", [False, True])
def test_execution_identity_migration_preserves_legacy_rows(legacy_row):
    import runpy
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text
    from multi_model_llm_text_ai_inference.database import SCHEMA_REVISION

    versions = Path(__file__).resolve().parents[1] / "db/migrations/versions"
    engine = make_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                for name in ("20261116_0001_initial.py", "20261117_0002_quota_maintenance.py"):
                    runpy.run_path(str(versions / name))["upgrade"]()
                if legacy_row:
                    conn.execute(text(
                        "INSERT INTO jobs (id,client_id,request_id,fingerprint,kind,purpose,"
                        "model_requested,prompt_sha256,config_sha256) VALUES "
                        "('j','owner','r','f','generation','general_chat','qwen3p8_flash_next','p','c')"
                    ))
                    conn.execute(text(
                        "INSERT INTO runs (id,job_id,model_id,quantization) "
                        "VALUES ('r','j','qwen3p8_flash_next','UD-IQ4_XS')"
                    ))
                migration = runpy.run_path(str(versions / "20261128_0003_execution_identity.py"))
                assert migration["revision"] == "20261128_0003"
                assert migration["down_revision"] == "20261117_0002"
                migration["upgrade"]()
                telemetry = runpy.run_path(str(versions / "20261212_0004_telemetry_clock.py"))
                assert telemetry["revision"] == SCHEMA_REVISION
                assert telemetry["down_revision"] == migration["revision"]
                telemetry["upgrade"]()
                with pytest.raises(RuntimeError, match="Downgrade disabled"):
                    telemetry["downgrade"]()
                with pytest.raises(RuntimeError, match="Downgrade disabled"):
                    migration["downgrade"]()
            actual = {col["name"]: col for col in inspect(conn).get_columns("runs")}
            assert set(actual) == {col.name for col in Run.__table__.columns}
            identity = ("execution_mode", "worker_environment", "worker_app", "worker_function")
            assert all(actual[name]["nullable"] for name in (*identity, "lifecycle_clock"))
            if legacy_row:
                row = conn.execute(text(
                    "SELECT model_id,execution_mode,worker_environment,worker_app,worker_function,lifecycle_clock FROM runs"
                )).one()
                assert tuple(row) == ("qwen3p8_flash_next", None, None, None, None, None)
            else:
                assert conn.execute(text("SELECT count(*) FROM runs")).scalar_one() == 0
    finally:
        engine.dispose()


def test_postgresql_migration_head_offline_sql(monkeypatch, capsys):
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from multi_model_llm_text_ai_inference.database import SCHEMA_REVISION

    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(root)
    # Offline SQL compilation only. This URL is deliberately non-production.
    monkeypatch.setenv("LLM_TEXT_MIGRATION_DATABASE_URL",
                       "postgresql+psycopg://fixture@localhost/never_use")
    config = Config(str(root / "db/alembic.ini"))
    assert ScriptDirectory.from_config(config).get_current_head() == SCHEMA_REVISION
    command.upgrade(config, "head", sql=True)
    output = capsys.readouterr().out
    for name in ("execution_mode", "worker_environment", "worker_app", "worker_function"):
        assert "ALTER TABLE runs ADD COLUMN " + name in output
    assert SCHEMA_REVISION in output


def test_cpu_claim_cannot_finish_with_nonmock_provenance():
    store = make_store()
    job = submit(store)
    run_id = job["runs"][0]["run_id"]
    token = store.claim_run(run_id)
    assert token and store.start_run(run_id, token)
    assert not store.finish_run(run_id, token,
                                {"type": "text", "text": "must not be accepted"},
                                {"mock": False})
    assert store.get("owner", job["job_id"])["status"] == "running"
    assert store.finish_run(run_id, token, {"type": "mock"}, {"mock": True})


def test_scoped_reconciliation_does_not_touch_other_stale_runs():
    store = make_store()
    first, second = submit(store), submit(store)
    run1, run2 = first["runs"][0]["run_id"], second["runs"][0]["run_id"]
    token1, token2 = store.claim_run(run1), store.claim_run(run2)
    assert token1 and token2
    with store.session_factory() as session:
        for run_id in (run1, run2):
            session.get(Run, run_id).dispatch_claimed_at = utcnow() - timedelta(minutes=40)
        session.commit()
    with pytest.raises(ValueError):
        store.reconcile_stale(apply=True, job_id=first["job_id"])
    assert store.reconcile_stale(apply=True, job_id=first["job_id"], run_id=run2) == 0
    assert store.reconcile_stale(job_id=first["job_id"], run_id=run1) == 1
    assert store.reconcile_stale(apply=True, job_id=first["job_id"], run_id=run1) == 1
    assert store.get("owner", second["job_id"])["status"] == "dispatching"
    assert store.get("owner", first["job_id"])["status"] == "dispatch_uncertain"
    assert store.claim_run(run1) is None
    with pytest.raises(RetryNotAllowed):
        store.retry_failed("owner", first["job_id"], run1)
    assert store.start_run(run1, token1)
    assert store.finish_run(run1, token1, {"type": "mock"}, {})
    assert store.get("owner", first["job_id"])["status"] == "completed"
