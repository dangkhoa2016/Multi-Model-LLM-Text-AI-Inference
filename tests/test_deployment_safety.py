from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_modal_cpu_entrypoint_has_two_independent_secret_mounts_and_no_gpu():
    source = (ROOT / "modal_app.py").read_text()
    assert 'secrets=[database_secret, auth_secret]' in source
    assert 'required_keys=["LLM_TEXT_OWNER_TOKEN"]' in source
    assert 'required_keys=["LLM_TEXT_DATABASE_URL"]' in source
    assert 'gpu=' not in source
    assert 'schedule=' not in source


def test_modal_cpu_gateway_installs_sdk_dependencies_for_private_dispatch():
    # The Modal runtime may expose its SDK without bundled Python dependencies.
    # A missing grpclib previously prevented GPU dispatch before a run claim.
    source = (ROOT / "modal_app.py").read_text()
    assert '"modal==' in source


def test_offline_create_secrets_dry_run_and_no_network(tmp_path, capsys, monkeypatch):
    helper = load(ROOT / "scripts/deployment/create_modal_secrets.py")
    env = tmp_path / "private.env"
    env.write_text("LLM_TEXT_OWNER_TOKEN=long-private-owner-token-123456789\n"
                   "LLM_TEXT_CLIENT_KEY_HASHES_JSON={}\n"
                   "LLM_TEXT_MODE=mock\n"
                   "LLM_TEXT_DATABASE_URL=postgresql+psycopg://owner@localhost/llm_test\n")
    env.chmod(0o600)
    monkeypatch.setattr(helper, "provision", lambda *_: pytest.fail("Dry-run used cloud API"))
    assert helper.main(["--env-file", str(env)]) == 0
    text = capsys.readouterr().out
    assert "long-private" not in text
    assert "postgresql+psycopg" not in text
    assert helper.main(["--env-file", str(env), "--apply"]) == 2


def test_unauthorized_or_malformed_get_probe_is_rejected_before_network():
    helper = load(ROOT / "scripts/deployment/verify_cpu_gateway.py")
    with pytest.raises(ValueError):
        helper.check("http://untrusted.example", "token")
    with pytest.raises(ValueError):
        helper.check("https://name:pass@example.com", "token")
    with pytest.raises(ValueError):
        helper.check("https://example.com/redirect", "token")


def test_versioned_postgresql_schema_guard_fails_closed_without_migration():
    from multi_model_llm_text_ai_inference.database import (
        Base, make_engine, verify_schema_revision,
    )
    engine = make_engine("sqlite+pysqlite:///:memory:")
    try:
        with pytest.raises(RuntimeError, match="schema"):
            verify_schema_revision(engine)
        Base.metadata.create_all(engine)
        with pytest.raises(RuntimeError, match="Alembic"):
            verify_schema_revision(engine)
    finally:
        engine.dispose()


@pytest.mark.parametrize("value", [
    None, "", " ", "not-a-url",
    "sqlite://", "sqlite:///./llm_text_local.sqlite3",
    "sqlite+pysqlite:///:memory:", "mysql+pymysql://host/database",
    "postgresql://localhost/database", "postgresql+psycopg2://localhost/database",
    "postgresql+psycopg://", "postgresql+psycopg://localhost/",
    " postgresql+psycopg://localhost/database",
    "postgresql+psycopg://localhost/database ",
])
def test_production_database_url_rejects_non_postgresql(value):
    from multi_model_llm_text_ai_inference.config import require_postgresql_database_url

    with pytest.raises(ValueError, match="Production requires explicit LLM_TEXT_DATABASE_URL"):
        require_postgresql_database_url(value)


def test_production_database_url_accepts_explicit_psycopg_with_named_database():
    from multi_model_llm_text_ai_inference.config import require_postgresql_database_url

    for value in (
        "postgresql+psycopg://db-user@db.example:5432/llm_text",
        "postgresql+psycopg://root@/llm_text?host=/var/run/postgresql",
        "postgresql+psycopg://db-user:example-secret@db.example/llm_text?sslmode=require",
    ):
        assert require_postgresql_database_url(value) == value


def test_production_entrypoint_refuses_sqlite_before_opening_any_connection(monkeypatch):
    from multi_model_llm_text_ai_inference import api

    def fail_if_engine_created(*_args, **_kwargs):
        pytest.fail("Production must reject SQLite before opening a database connection")

    monkeypatch.setattr(api, "make_engine", fail_if_engine_created)
    monkeypatch.setenv("LLM_TEXT_OWNER_TOKEN", "cpu-guard-test-owner-token-0123456789")
    for value in (None, "", "sqlite+pysqlite:///:memory:",
                  "sqlite:///./llm_text_local.sqlite3",
                  "postgresql+psycopg2://localhost/llm_text"):
        if value is None:
            monkeypatch.delenv("LLM_TEXT_DATABASE_URL", raising=False)
        else:
            monkeypatch.setenv("LLM_TEXT_DATABASE_URL", value)
        with pytest.raises(ValueError, match="Production requires explicit LLM_TEXT_DATABASE_URL"):
            api.production_app()


def test_production_entrypoint_does_not_echo_postgresql_password(monkeypatch):
    from multi_model_llm_text_ai_inference import api

    secret = "PRODUCTION_GUARD_PRIVATE_PASSWORD_123"
    monkeypatch.setenv("LLM_TEXT_OWNER_TOKEN", "cpu-guard-test-owner-token-0123456789")
    monkeypatch.setenv("LLM_TEXT_DATABASE_URL", "sqlite:///tmp/" + secret)
    with pytest.raises(ValueError) as raised:
        api.production_app()
    assert secret not in str(raised.value)


def test_local_cli_uses_local_factory_and_never_starts_a_server_in_test(monkeypatch):
    import uvicorn

    from multi_model_llm_text_ai_inference.local import run

    captured = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: captured.update(
        {"app": app, **options}))
    run()
    assert captured["app"] == "multi_model_llm_text_ai_inference.api:create_api"
    assert captured["factory"] is True
    assert captured["host"] == "127.0.0.1"
    assert captured["workers"] == 1  # Explicitly one local ASGI gateway process.
    assert captured["reload"] is False
    assert captured["proxy_headers"] is False


def test_modal_cpu_worker_uses_same_production_postgresql_guard():
    source = (ROOT / "modal_app.py").read_text()
    assert "from multi_model_llm_text_ai_inference.api import production_app" in source
    assert "from multi_model_llm_text_ai_inference.config import require_postgresql_database_url" in source
    assert 'require_postgresql_database_url(os.environ.get("LLM_TEXT_DATABASE_URL"))' in source


def test_modal_cpu_gateway_single_container_source_policy():
    """F-02: CI must catch accidental increases to the ASGI gateway replica cap.

    This is a source-level invariant, not proof of the deployed autoscaler
    state, a global count across versions, or cross-replica rate limiting.
    """
    import ast

    tree = ast.parse((ROOT / "modal_app.py").read_text(encoding="utf-8"))
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    gateway = functions["cpu_gateway"]
    worker = functions["cpu_mock_job_worker"]

    def app_function_settings(function):
        definitions = [deco for deco in function.decorator_list
                       if isinstance(deco, ast.Call)
                       and isinstance(deco.func, ast.Attribute)
                       and isinstance(deco.func.value, ast.Name)
                       and deco.func.value.id == "app" and deco.func.attr == "function"]
        assert len(definitions) == 1, "Expected exactly one @app.function declaration"
        return {kw.arg: ast.literal_eval(kw.value) for kw in definitions[0].keywords
                if kw.arg in ("name", "max_containers", "min_containers", "buffer_containers")}

    gateway_settings = app_function_settings(gateway)
    worker_settings = app_function_settings(worker)
    assert gateway_settings["name"] == "llm_text_cpu_gateway"
    assert gateway_settings["max_containers"] == 1
    assert gateway_settings["min_containers"] == 0
    assert gateway_settings.get("buffer_containers", 0) == 0
    assert worker_settings["name"] == "llm_text_cpu_mock_job_worker"
    assert any(isinstance(deco, ast.Call)
               and isinstance(deco.func, ast.Attribute)
               and deco.func.attr == "asgi_app" for deco in gateway.decorator_list)


@pytest.mark.parametrize("bad_url", [
    "postgresql+psycopg://review@localhost",
    "postgresql+psycopg://review@localhost:invalid/review_db",
    "postgresql+psycopg://review@localhost:65536/review_db",
])
def test_provisioning_dry_run_matches_runtime_database_guard(
    bad_url, tmp_path, monkeypatch, capsys,
):
    from multi_model_llm_text_ai_inference.config import require_postgresql_database_url

    helper = load(ROOT / "scripts/deployment/create_modal_secrets.py")
    private = tmp_path / "private.env"
    private.write_text(
        "LLM_TEXT_OWNER_TOKEN=long-private-owner-token-123456789\n"
        "LLM_TEXT_CLIENT_KEY_HASHES_JSON={}\nLLM_TEXT_MODE=mock\n"
        f"LLM_TEXT_DATABASE_URL={bad_url}\n",
        encoding="utf-8",
    )
    private.chmod(0o600)
    monkeypatch.setattr(helper, "provision",
                        lambda *_: pytest.fail("Provisioning must reject before provider use"))
    with pytest.raises(ValueError):
        require_postgresql_database_url(bad_url)
    assert helper.main(["--env-file", str(private)]) == 2
    assert helper.main(["--env-file", str(private), "--apply",
                        "--profile", "offline", "--environment", "offline"]) == 2
    output = capsys.readouterr()
    assert bad_url not in output.out + output.err
    assert "long-private" not in output.out + output.err


@pytest.mark.parametrize("bad_url", [
    "postgresql+psycopg://review:secret@localhost:5432/review_db?port=invalid",
    "postgresql+psycopg://review:secret@localhost:5432/review_db?port=65536",
    "postgresql+psycopg://review:secret@localhost/review_db?port=0",
    "postgresql+psycopg://review:secret@localhost/review_db?port=-1",
    "postgresql+psycopg://review:secret@localhost/review_db?host=primary:65536",
    "postgresql+psycopg://review:secret@localhost/review_db?host=a:5432&host=b:99999",
    "postgresql+psycopg://review:secret@localhost/review_db?host=a:5432&host=b:invalid",
    "postgresql+psycopg://review:secret@localhost/review_db?host=a&host=b&port=5432",
    "postgresql+psycopg://review:secret@localhost/review_db?host=a&host=b:65536",
    "postgresql+psycopg://review:secret@localhost/review_db?host=a,b&port=,0",
    "postgresql+psycopg://review:secret@localhost/review_db?host=a:0&host=b",
    "postgresql+psycopg://review:secret@localhost/review_db?port=5_432",
    "postgresql+psycopg://review:secret@localhost/review_db?port=٥٤٣٢",
])
def test_effective_database_ports_fail_closed_before_provisioning(
    bad_url, tmp_path, monkeypatch, capsys,
):
    """Use the driver-derived effective port, including query/host overrides."""
    from multi_model_llm_text_ai_inference.config import require_postgresql_database_url

    secret = "secret"
    with pytest.raises(ValueError) as raised:
        require_postgresql_database_url(bad_url)
    assert secret not in str(raised.value)
    assert bad_url not in str(raised.value)

    helper = load(ROOT / "scripts/deployment/create_modal_secrets.py")
    file = tmp_path / "owner-only.env"
    file.write_text(
        "LLM_TEXT_OWNER_TOKEN=long-private-owner-token-123456789\n"
        "LLM_TEXT_CLIENT_KEY_HASHES_JSON={}\nLLM_TEXT_MODE=mock\n"
        f"LLM_TEXT_DATABASE_URL={bad_url}\n",
        encoding="utf-8",
    )
    file.chmod(0o600)
    monkeypatch.setattr(
        helper, "provision",
        lambda *_: pytest.fail("Invalid DB configuration reached a provider call"),
    )
    assert helper.main(["--env-file", str(file)]) == 2
    assert helper.main(["--env-file", str(file), "--apply",
                        "--profile", "offline", "--environment", "offline"]) == 2
    output = capsys.readouterr()
    assert bad_url not in output.out + output.err
    assert secret not in output.out + output.err


@pytest.mark.parametrize("valid_url", [
    "postgresql+psycopg://review@localhost:5432/review_db?port=5433",
    "postgresql+psycopg://review@localhost/review_db?host=primary:5432&host=standby:5433",
    "postgresql+psycopg://review@localhost/review_db?host=primary,standby&port=5432,5433",
    "postgresql+psycopg://review@localhost/review_db?port=5432",
    "postgresql+psycopg://review@/review_db?host=/var/run/postgresql",
    "postgresql+psycopg://review@localhost/review_db?host=::1",
    "postgresql+psycopg://review@/review_db?host=/var/run/postgresql:instance",
])
def test_effective_database_ports_preserve_supported_valid_forms(valid_url):
    from multi_model_llm_text_ai_inference.config import require_postgresql_database_url

    assert require_postgresql_database_url(valid_url) == valid_url


@pytest.mark.parametrize("query", [
    "host=primary&host=standby",
    "host=primary&host=standby:5433",
    "host=primary,standby&port=5432,",
    "host=primary:5432&host=standby&host=backup:5434",
    "host=primary,standby",
])
def test_default_multihost_ports_remain_valid_for_provisioning(
    query, tmp_path, monkeypatch, capsys,
):
    """Libpq's per-host default ports must not prevent offline provisioning."""
    from multi_model_llm_text_ai_inference.config import require_postgresql_database_url

    url = f"postgresql+psycopg://review@localhost/review_db?{query}"
    assert require_postgresql_database_url(url) == url
    helper = load(ROOT / "scripts/deployment/create_modal_secrets.py")
    private = tmp_path / "private.env"
    token = "private-default-port-fixture-0123456789"
    private.write_text(
        f"LLM_TEXT_OWNER_TOKEN={token}\n"
        f"LLM_TEXT_DATABASE_URL={url}\nLLM_TEXT_MODE=mock\n",
        encoding="utf-8",
    )
    private.chmod(0o600)
    monkeypatch.setattr(
        helper, "provision", lambda *_: pytest.fail("Dry-run reached a provider"),
    )
    assert helper.main(["--env-file", str(private)]) == 0
    output = capsys.readouterr()
    assert "DRY RUN PASS" in output.out
    assert token not in output.out + output.err
    assert url not in output.out + output.err


def test_database_url_guard_supports_legacy_public_dialect_interface(monkeypatch):
    """Earlier supported SQLAlchemy 2.0 releases have no private host splitter."""
    import sqlalchemy.dialects.postgresql.psycopg as driver
    from multi_model_llm_text_ai_inference.config import require_postgresql_database_url

    class LegacyDialect:
        def create_connect_args(self, url):
            return [], url.translate_connect_args(username="user", database="dbname")

    monkeypatch.setattr(driver, "PGDialect_psycopg", LegacyDialect)
    url = "postgresql+psycopg://review@localhost:5432/review_db"
    assert require_postgresql_database_url(url) == url
