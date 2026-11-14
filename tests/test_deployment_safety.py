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
