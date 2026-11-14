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


def test_modal_cpu_entrypoint_has_three_independent_secret_mounts_and_no_gpu():
    source = (ROOT / "modal_app.py").read_text()
    assert 'secrets=[database_secret, auth_secret, redis_secret]' in source
    assert 'required_keys=["LLM_TEXT_REDIS_URL"]' in source
    assert 'required_keys=["LLM_TEXT_API_BEARER_TOKEN"]' in source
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
    env.write_text("LLM_TEXT_API_BEARER_TOKEN=long-private-owner-token-123456789\n"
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
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", "cpu-guard-test-owner-token-0123456789")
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
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", "cpu-guard-test-owner-token-0123456789")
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


def test_nanbeige_q8_uses_shared_database_secret_by_default():
    source = (ROOT / "modal_gpu_nanbeige.py").read_text()
    assert 'resolve_worker_database_secret_name("multi-model-llm-text-nanbeige-postgresql")' in source
    assert '"multi-model-llm-text-nanbeige-postgresql", required_keys=' not in source


def test_modal_gateway_requires_shared_guard_and_configurable_scaling():
    source = (ROOT / "modal_app.py").read_text()
    assert 'container_limits("GATEWAY")' in source
    assert 'required_keys=["LLM_TEXT_REDIS_URL"]' in source
    assert 'secrets=[database_secret, auth_secret, redis_secret]' in source
    for entry, component in (
        ("modal_gpu_qwen.py", "QWEN"), ("modal_gpu_ornith.py", "ORNITH"),
        ("modal_gpu_nanbeige.py", "NANBEIGE"), ("modal_gpu_muse.py", "MUSE"),
    ):
        assert f'container_limits("{component}")' in (ROOT / entry).read_text()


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
        "LLM_TEXT_API_BEARER_TOKEN=long-private-owner-token-123456789\n"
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
        "LLM_TEXT_API_BEARER_TOKEN=long-private-owner-token-123456789\n"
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
        f"LLM_TEXT_API_BEARER_TOKEN={token}\n"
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


@pytest.mark.parametrize("component,entry,model,default_gpu,default_cpu,default_memory", [
    ("QWEN", "modal_gpu_qwen.py", "qwen3p8_flash_next", "L40S", 8, 98304),
    ("ORNITH", "modal_gpu_ornith.py", "ornith_1_5_35b_a3b", "L40S", 2, 8192),
    ("NANBEIGE", "modal_gpu_nanbeige.py", "nanbeige4_3_33b", "L40S", 2, 8192),
    ("MUSE", "modal_gpu_muse.py", "muse_glimmer_30b", "L40S", 2, 8192),
])
def test_modal_resource_overrides_match_durable_route(
    monkeypatch, component, entry, model, default_gpu, default_cpu, default_memory,
):
    import runpy
    import sys
    from types import SimpleNamespace

    from multi_model_llm_text_ai_inference.config import Settings

    captured = {}
    def capture(kind, name):
        captured[kind] = name
        return SimpleNamespace(with_mount_options=lambda **kw: object())
    class Image:
        def __getattr__(self, _name):
            return lambda *args, **kwargs: self
    def app(name):
        captured["app"] = name
        def function(**kwargs):
            captured["function"] = kwargs
            return lambda fn: fn
        return SimpleNamespace(function=function)
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        App=app,
        Volume=SimpleNamespace(from_name=lambda name, **kw: capture("volume", name)),
        Secret=SimpleNamespace(from_name=lambda name, **kw: capture("secret", name)),
        Image=SimpleNamespace(from_registry=lambda *a, **kw: Image()),
    ))
    monkeypatch.setitem(sys.modules, "modal.config", SimpleNamespace(config={"environment": "team-env"}))
    prefix = f"LLM_TEXT_{component}_"
    monkeypatch.setenv(prefix + "APP_NAME", "team-app")
    monkeypatch.setenv(prefix + "WEIGHTS_VOLUME", "team-weights")
    monkeypatch.setenv("LLM_TEXT_DATABASE_SECRET_NAME", "team-database")
    monkeypatch.setenv(prefix + "GPU", "H100")
    monkeypatch.setenv(prefix + "CPU", "6")
    monkeypatch.setenv(prefix + "MEMORY_MIB", "32768")
    monkeypatch.setenv(prefix + "TIMEOUT_SECONDS", "1800")
    monkeypatch.setenv(prefix + "MAX_CONTAINERS", "3")
    monkeypatch.setenv(prefix + "THREADS", "7")
    monkeypatch.setenv("LLM_TEXT_GPU_DENIED_DATABASES", "retired_fixture")
    monkeypatch.setenv("LLM_TEXT_API_BEARER_TOKEN", "not-forwarded-token-fixture-0123456789")
    runpy.run_path(str(ROOT / entry))
    assert captured["app"] == "team-app"
    assert captured["volume"] == "team-weights"
    assert captured["secret"] == "team-database"
    cfg = captured["function"]
    assert (cfg["gpu"], cfg["cpu"], cfg["memory"], cfg["timeout"]) == ("H100", 6, 32768, 1800)
    assert cfg["min_containers"] == 0 and cfg["max_containers"] == 3 and cfg["retries"] == 0
    assert cfg["env"]["LLM_TEXT_WORKER_ENVIRONMENT"] == "team-env"
    assert cfg["env"]["LLM_TEXT_GPU_DENIED_DATABASES"] == "retired_fixture"
    assert "LLM_TEXT_API_BEARER_TOKEN" not in cfg["env"]
    if component != "QWEN":
        assert cfg["env"][prefix + "THREADS"] == "7"
    else:
        assert prefix + "THREADS" not in cfg["env"]
    route = Settings(mode="modal", enabled_models=(model,), gpu_worker_environment="team-env",
                     owner_token="synthetic-owner-token-0123456789").resolve_route(model)
    assert (route.worker_app, route.worker_function, route.worker_environment) == (
        "team-app", cfg["name"], "team-env")
    for suffix in ("GPU", "CPU", "MEMORY_MIB", "TIMEOUT_SECONDS", "MAX_CONTAINERS"):
        monkeypatch.delenv(prefix + suffix)
    runpy.run_path(str(ROOT / entry))
    cfg = captured["function"]
    assert (cfg["gpu"], cfg["cpu"], cfg["memory"]) == (default_gpu, default_cpu, default_memory)
    assert cfg["max_containers"] == 1


def test_gateway_allowlist_and_custom_bindings(monkeypatch):
    import runpy
    import sys
    from types import SimpleNamespace

    from multi_model_llm_text_ai_inference.config import Settings
    captured = {}
    class Image:
        def __getattr__(self, _name):
            return lambda *args, **kwargs: self
    def app(name):
        captured["app"] = name
        def function(**kwargs):
            captured[kwargs["name"]] = kwargs
            return lambda fn: fn
        return SimpleNamespace(function=function)
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(
        App=app, Secret=SimpleNamespace(from_name=lambda name, **kw: name),
        Image=SimpleNamespace(debian_slim=lambda **kw: Image()),
        asgi_app=lambda: lambda fn: fn,
    ))
    values = {
        "GATEWAY_APP_NAME": "team-gateway", "AUTH_SECRET_NAME": "team-auth",
        "DATABASE_SECRET_NAME": "team-db", "REDIS_SECRET_NAME": "team-redis",
        "GATEWAY_CPU": "3", "GATEWAY_MEMORY_MIB": "2048",
        "POSTGRES_POOL_SIZE": "9", "ACCESS_AUDIT_ENABLED": "1",
        "MAX_REQUESTS_PER_MINUTE_PER_PEER": "250", "RETENTION_DAYS": "45",
        "API_BEARER_TOKEN": "synthetic-secret-not-forwarded",
        "DATABASE_URL": "synthetic-secret-not-forwarded",
        "REDIS_URL": "synthetic-secret-not-forwarded",
    }
    for key, value in values.items():
        monkeypatch.setenv("LLM_TEXT_" + key, value)
    runpy.run_path(str(ROOT / "modal_app.py"))
    gateway = captured["llm_text_cpu_gateway"]
    assert captured["app"] == "team-gateway"
    assert gateway["secrets"] == ["team-db", "team-auth", "team-redis"]
    assert gateway["cpu"] == 3 and gateway["memory"] == 2048
    assert gateway["env"]["LLM_TEXT_POSTGRES_POOL_SIZE"] == "9"
    assert gateway["env"]["LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER"] == "250"
    assert gateway["env"]["LLM_TEXT_ACCESS_AUDIT_ENABLED"] == "1"
    assert gateway["env"]["LLM_TEXT_RETENTION_DAYS"] == "45"
    assert not {"LLM_TEXT_API_BEARER_TOKEN", "LLM_TEXT_DATABASE_URL", "LLM_TEXT_REDIS_URL"} & gateway["env"].keys()
    route = Settings(mode="modal-cpu-mock", owner_token="synthetic-owner-token-0123456789").resolve_route("qwen3p8_flash_next")
    assert route.worker_app == "team-gateway"


@pytest.mark.parametrize("key,value", [
    ("GPU", "H100:2"), ("CPU", "nan"), ("MEMORY_MIB", "0"), ("TIMEOUT_SECONDS", "-2"),
])
def test_invalid_resource_override_rejected(monkeypatch, key, value):
    from multi_model_llm_text_ai_inference.autoscaling import cpu_count, gpu_type, positive_int
    monkeypatch.setenv("LLM_TEXT_MUSE_" + key, value)
    with pytest.raises(ValueError):
        if key == "GPU":
            gpu_type("MUSE")
        elif key == "CPU":
            cpu_count("MUSE", 2)
        else:
            positive_int("MUSE", key, 8192, 1048576)


def test_local_port_override_stays_loopback(monkeypatch):
    import uvicorn
    from multi_model_llm_text_ai_inference.local import run
    captured = {}
    monkeypatch.setenv("LLM_TEXT_LOCAL_PORT", "9876")
    monkeypatch.setattr(uvicorn, "run", lambda _app, **kw: captured.update(kw))
    run()
    assert captured["port"] == 9876 and captured["host"] == "127.0.0.1"


def test_cpu_secret_helper_supports_custom_names_and_tls_redis(monkeypatch, tmp_path):
    helper = load(ROOT / "scripts/deployment/create_modal_secrets.py")
    file = tmp_path / "private.env"
    file.write_text("LLM_TEXT_API_BEARER_TOKEN=synthetic-owner-token-0123456789\n"
                    "LLM_TEXT_DATABASE_URL=postgresql+psycopg://u:p@localhost/test_db\n"
                    "LLM_TEXT_REDIS_URL=rediss://fixture.example:6379/0\n")
    file.chmod(0o600)
    for key, value in (("AUTH_SECRET_NAME", "team-auth"), ("DATABASE_SECRET_NAME", "team-db"),
                       ("REDIS_SECRET_NAME", "team-redis")):
        monkeypatch.setenv("LLM_TEXT_" + key, value)
    fields = helper.read_env(file)
    entries = dict(helper.secret_entries(fields))
    assert set(entries) == {"team-auth", "team-db", "team-redis"}
    assert set(entries["team-redis"]) == {"LLM_TEXT_REDIS_URL"}
    monkeypatch.setattr(helper, "provision", lambda *_: pytest.fail("Unexpected provisioning"))
    assert helper.main(["--env-file", str(file)]) == 0
    monkeypatch.setenv("LLM_TEXT_REDIS_SECRET_NAME", "team-db")
    assert helper.main(["--env-file", str(file)]) == 2
