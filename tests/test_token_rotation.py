"""Offline token-rotation helper: secrets never leave private fixtures."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/deployment/rotate_api_tokens.py"
spec = importlib.util.spec_from_file_location("rotate_api_tokens", SCRIPT)
module = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(module)
OLD = "old-private-example-token-123456789"
NEW = "new-private-example-token-987654321"
OWNER_CURRENT = "owner-current-example-token-0123456789"


def private_file(path: Path, content: str) -> Path:
    path.write_text(content)
    path.chmod(0o600)
    return path


def arguments(tmp_path, *, mode="owner", step="replace") -> list[str]:
    args = ["--mode", mode, "--step", step, "--env-file", str(tmp_path / "private.env"),
            "--old-token-file", str(tmp_path / "old.token"), "--new-token-file", str(tmp_path / "new.token")]
    if mode == "client":
        args += ["--client-id", "rails_client"]
    return args


@pytest.fixture
def private_setup(tmp_path):
    old_hash = hashlib.sha256(OLD.encode()).hexdigest()
    private_file(tmp_path / "private.env", "# Keep this comment\n" +
                 f"LLM_TEXT_API_BEARER_TOKEN={OWNER_CURRENT}\n" +
                 "LLM_TEXT_CLIENT_KEY_HASHES_JSON=" +
                 json.dumps({"rails_client": [old_hash]}) + "\n")
    private_file(tmp_path / "old.token", OLD + "\n")
    private_file(tmp_path / "new.token", NEW + "\n")
    return tmp_path


def test_owner_dry_run_then_apply_without_secret_in_output(private_setup, capsys):
    private_file(private_setup / "old.token", OWNER_CURRENT + "\n")
    args = arguments(private_setup)
    before = (private_setup / "private.env").read_text()
    assert module.main(args) == 0
    assert (private_setup / "private.env").read_text() == before
    assert module.main(args + ["--apply"]) == 0
    updated = private_setup / "private.env"
    assert f"LLM_TEXT_API_BEARER_TOKEN={NEW}" in updated.read_text()
    assert "# Keep this comment" in updated.read_text()
    assert updated.stat().st_mode & 0o077 == 0
    output = capsys.readouterr().out
    assert OLD not in output and NEW not in output


def test_client_stage_and_finalize_preserve_owner(private_setup):
    args = arguments(private_setup, mode="client", step="stage")
    assert module.main(args + ["--apply"]) == 0
    staged = (private_setup / "private.env").read_text()
    assert f"LLM_TEXT_API_BEARER_TOKEN={OWNER_CURRENT}" in staged
    hashes = json.loads(module.get_value(staged.splitlines(), "LLM_TEXT_CLIENT_KEY_HASHES_JSON")[1])
    assert len(hashes["rails_client"]) == 2
    final_args = arguments(private_setup, mode="client", step="finalize")
    assert module.main(final_args + ["--apply"]) == 0
    final = (private_setup / "private.env").read_text()
    hashes = json.loads(module.get_value(final.splitlines(), "LLM_TEXT_CLIENT_KEY_HASHES_JSON")[1])
    assert hashes["rails_client"] == [hashlib.sha256(NEW.encode()).hexdigest()]
    assert OLD not in hashes["rails_client"]


def test_client_finalization_without_preparing_replacement_fails_closed(private_setup, capsys):
    before = (private_setup / "private.env").read_text()
    assert module.main(arguments(private_setup, mode="client", step="finalize") + ["--apply"]) == 2
    assert (private_setup / "private.env").read_text() == before
    assert OLD not in capsys.readouterr().out


def test_mismatched_owner_fails_without_modifying_env(private_setup):
    private_file(private_setup / "old.token", "not-the-current-private-token-000001\n")
    before = (private_setup / "private.env").read_text()
    assert module.main(arguments(private_setup) + ["--apply"]) == 2
    assert (private_setup / "private.env").read_text() == before


def test_world_readable_or_symlinked_token_rejected(private_setup):
    token = private_setup / "new.token"
    token.chmod(0o644)
    assert module.main(arguments(private_setup)) == 2
    token.chmod(0o600)
    token.unlink()
    token.symlink_to(private_setup / "old.token")
    assert module.main(arguments(private_setup)) == 2


def test_duplicate_env_key_rejected(private_setup):
    path = private_setup / "private.env"
    path.write_text(path.read_text() + f"LLM_TEXT_API_BEARER_TOKEN={OLD}\n")
    assert module.main(arguments(private_setup) + ["--apply"]) == 2


def test_client_rotation_keeps_same_client_id_across_new_key(private_setup):
    from multi_model_llm_text_ai_inference.auth_guard import AccessGuard
    from multi_model_llm_text_ai_inference.config import Settings
    from conftest import OWNER

    def configured_client():
        value = module.get_value((private_setup / "private.env").read_text().splitlines(),
                                 "LLM_TEXT_CLIENT_KEY_HASHES_JSON")[1]
        return AccessGuard(Settings(owner_token=OWNER,
                                    client_key_hashes={key: tuple(v) for key, v in json.loads(value).items()}))

    old = configured_client()
    assert old.authenticate("192.0.2.1", f"Bearer {OLD}")[0] == "rails_client"
    args = arguments(private_setup, mode="client", step="stage")
    assert module.main(args + ["--apply"]) == 0
    staged = configured_client()
    assert staged.authenticate("192.0.2.1", f"Bearer {NEW}")[0] == "rails_client"
    assert staged.authenticate("192.0.2.1", f"Bearer {OLD}")[0] == "rails_client"
    assert module.main(arguments(private_setup, mode="client", step="finalize") + ["--apply"]) == 0
    finalized = configured_client()
    assert finalized.authenticate("192.0.2.1", f"Bearer {NEW}")[0] == "rails_client"
    assert finalized.authenticate("192.0.2.2", f"Bearer {OLD}")[0] is None


def test_client_job_recovery_after_token_rotation_and_gateway_restart(private_setup):
    from fastapi.testclient import TestClient
    from multi_model_llm_text_ai_inference.api import create_api
    from multi_model_llm_text_ai_inference.config import Settings
    from conftest import OWNER
    from uuid import uuid4

    database_url = f"sqlite:///{private_setup / 'persistent-jobs.sqlite3'}"
    def settings_from_file():
        config = module.get_value((private_setup / "private.env").read_text().splitlines(),
                                  "LLM_TEXT_CLIENT_KEY_HASHES_JSON")[1]
        return Settings(database_url=database_url, owner_token=OWNER,
                        client_key_hashes={name: tuple(digests) for name, digests
                                           in json.loads(config).items()})

    req_id = str(uuid4())
    job_id = None
    with TestClient(create_api(settings_from_file())) as gateway:
        response = gateway.post("/v1/jobs/generations", json={
            "request_id": req_id, "model": "finance_assistant",
            "purpose": "general_chat", "messages": [{"role": "user", "content": "Private context"}],
        }, headers={"Authorization": "Bearer " + OLD})
        assert response.status_code == 202
        job_id = response.json()["job_id"]

    stage_args = arguments(private_setup, mode="client", step="stage")
    assert module.main(stage_args + ["--apply"]) == 0
    with TestClient(create_api(settings_from_file())) as gateway:
        assert gateway.get(f"/v1/jobs/by-request/{req_id}",
                           headers={"Authorization": "Bearer " + NEW}).json()["job_id"] == job_id
        assert gateway.get(f"/v1/jobs/{job_id}",
                           headers={"Authorization": "Bearer " + OLD}).status_code == 200

    finalize_args = arguments(private_setup, mode="client", step="finalize")
    assert module.main(finalize_args + ["--apply"]) == 0
    with TestClient(create_api(settings_from_file())) as gateway:
        assert gateway.get(f"/v1/jobs/{job_id}",
                           headers={"Authorization": "Bearer " + NEW}).status_code == 200
        assert gateway.get(f"/v1/jobs/{job_id}",
                           headers={"Authorization": "Bearer " + OLD}).status_code == 401


def test_stage_rejects_cross_client_digest_collision(private_setup):
    env = private_setup / "private.env"
    mapping = json.loads(module.get_value(env.read_text().splitlines(),
                                          "LLM_TEXT_CLIENT_KEY_HASHES_JSON")[1])
    mapping["another_client"] = [hashlib.sha256(NEW.encode()).hexdigest()]
    env.write_text(f"LLM_TEXT_API_BEARER_TOKEN={OWNER_CURRENT}\nLLM_TEXT_CLIENT_KEY_HASHES_JSON=" +
                   json.dumps(mapping) + "\n")
    before = env.read_bytes()
    assert module.main(arguments(private_setup, mode="client", step="stage") + ["--apply"]) == 2
    assert env.read_bytes() == before


def test_owner_rotation_rejects_existing_client_token(private_setup):
    env = private_setup / "private.env"
    mapping = json.loads(module.get_value(env.read_text().splitlines(),
                                          "LLM_TEXT_CLIENT_KEY_HASHES_JSON")[1])
    mapping["another_client"] = [hashlib.sha256(NEW.encode()).hexdigest()]
    env.write_text(f"LLM_TEXT_API_BEARER_TOKEN={OWNER_CURRENT}\nLLM_TEXT_CLIENT_KEY_HASHES_JSON=" +
                   json.dumps(mapping) + "\n")
    before = env.read_bytes()
    private_file(private_setup / "old.token", OWNER_CURRENT + "\n")
    assert module.main(arguments(private_setup, mode="owner") + ["--apply"]) == 2
    assert env.read_bytes() == before


def test_owner_rotation_succeeds_without_optional_client_map(private_setup):
    env = private_setup / "private.env"
    env.write_text(f"LLM_TEXT_API_BEARER_TOKEN={OWNER_CURRENT}\n")
    private_file(private_setup / "old.token", OWNER_CURRENT + "\n")
    assert module.main(arguments(private_setup, mode="owner") + ["--apply"]) == 0
    assert f"LLM_TEXT_API_BEARER_TOKEN={NEW}" in env.read_text()
