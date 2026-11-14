"""CPU-only safety checks for the new Nanbeige database identity policy."""
from __future__ import annotations

from hashlib import sha256

import pytest

from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import (
    ORNITH_EVIDENCE_DATABASE_DIGESTS, require_isolated_nanbeige_database_url,
)

# Historical database name, represented as a fixture for the exact identity check.
RETIRED_GPU_DATABASE = bytes.fromhex("6c6c6d5f746578745f6770755f70325f73746167696e67").decode("ascii")

ORIGINALS = {
    RETIRED_GPU_DATABASE,
    "llm_text_gpu_p2_diag_20261120",
    "llm_text_gpu_p2_response_diag_20261120",
    "llm_text_gpu_p2_content160_diag_20261120",
}
ORNITH_DATABASE_CASES = [
    pytest.param(name, id=f"archived-evidence-db-{index}")
    for index, name in enumerate(sorted(ORIGINALS), 1)
]


def test_four_exact_ornith_evidence_databases_are_protected():
    assert ORNITH_EVIDENCE_DATABASE_DIGESTS == {sha256(name.encode()).hexdigest() for name in ORIGINALS}
    for original in ORIGINALS:
        url = f"postgresql+psycopg://local:test@127.0.0.1:5432/{original}"
        with pytest.raises(ValueError):
            require_isolated_nanbeige_database_url(url, original)


def test_dedicated_new_database_passes_without_connecting():
    url = "postgresql+psycopg://local:test@127.0.0.1:5432/nanbeige_gpu_candidate"
    assert require_isolated_nanbeige_database_url(
        url, "nanbeige_gpu_candidate",
    ) == url


@pytest.mark.parametrize("expected", [
    "", "postgres", "nanbeige-other", "../malicious", None,
    pytest.param(RETIRED_GPU_DATABASE, id="archived-db"),
])
def test_incorrect_expected_database_fails_closed(expected):
    url = "postgresql+psycopg://local:test@127.0.0.1:5432/nanbeige_gpu_candidate"
    with pytest.raises(ValueError):
        require_isolated_nanbeige_database_url(url, expected)


@pytest.mark.parametrize("url", [
    "sqlite:///temporary.sqlite3",
    pytest.param(
        f"postgresql+psycopg://local:test@127.0.0.1:5432/{RETIRED_GPU_DATABASE}",
        id="archived-db-url",
    ),
    "postgresql+psycopg://local:test@127.0.0.1:5432/other_db",
    None,
])
def test_wrong_database_url_fails_before_connection(url):
    with pytest.raises(ValueError):
        require_isolated_nanbeige_database_url(url, "nanbeige_gpu_candidate")

@pytest.mark.parametrize("dbname", ORNITH_DATABASE_CASES)
def test_production_gateway_refuses_ornith_database_before_connecting(
    monkeypatch, dbname,
):
    from multi_model_llm_text_ai_inference import api
    from multi_model_llm_text_ai_inference.config import Settings

    url = f"postgresql+psycopg://local:test@127.0.0.1:5432/{dbname}"
    settings = Settings(
        gpu_worker_environment="nanbeige-private",
        mode="modal-gpu-nanbeige", database_url=url,
        owner_token="cpu-test-owner-token-0123456789",
        gpu_nanbeige_enabled=True, max_outstanding_jobs_per_client=1,
        max_pending_runs_per_model=1, max_jobs_per_day_per_client=5,
        max_model_runs_per_day_per_client=5,
    )
    monkeypatch.setattr(
        Settings, "from_environment", classmethod(lambda cls: settings),
    )
    monkeypatch.setenv("LLM_TEXT_DATABASE_URL", url)
    monkeypatch.setattr(
        api, "create_api",
        lambda *_args, **_kwargs: pytest.fail("Unexpected database connect"),
    )
    with pytest.raises(ValueError, match="approved private PostgreSQL database"):
        api.production_app()

def test_shared_inference_database_is_accepted_without_any_io():
    from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import (
        require_approved_nanbeige_database_url,
    )
    url = (
        "postgresql+psycopg://test:secret@ep-test.neon.tech/"
        "llm_text_inference?sslmode=require"
    )
    assert require_approved_nanbeige_database_url(url, "llm_text_inference") == url


@pytest.mark.parametrize("db", ["postgres", "neondb", *ORNITH_DATABASE_CASES])
def test_shared_database_policy_rejects_system_and_ornith(db):
    from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import (
        require_approved_nanbeige_database_url,
    )
    url = f"postgresql+psycopg://u:p@127.0.0.1:5432/{db}"
    with pytest.raises(ValueError):
        require_approved_nanbeige_database_url(url, db)


def test_neon_requires_explicit_tls_and_expected_name():
    from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import (
        require_approved_nanbeige_database_url,
    )
    plain = "postgresql+psycopg://u:p@ep-test.neon.tech/llm_text_inference"
    with pytest.raises(ValueError, match="requires TLS"):
        require_approved_nanbeige_database_url(plain, "llm_text_inference")
    secure = plain + "?sslmode=require"
    with pytest.raises(ValueError, match="identity mismatch"):
        require_approved_nanbeige_database_url(secure, "other_db")


def test_gpu_workers_share_one_database_url():
    from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import (
        require_shared_gpu_database_url,
    )
    url = "postgresql+psycopg://u:p@ep-test.neon.tech/llm_text_staging?sslmode=require"
    assert require_shared_gpu_database_url(url) == url


@pytest.mark.parametrize("dbname", ["postgres", "neondb", *ORNITH_DATABASE_CASES])
def test_shared_gpu_policy_refuses_protected_database(dbname):
    from multi_model_llm_text_ai_inference.gpu_nanbeige_policy import (
        require_shared_gpu_database_url,
    )
    url = f"postgresql+psycopg://u:p@127.0.0.1:5432/{dbname}"
    with pytest.raises(ValueError, match="approved private PostgreSQL database"):
        require_shared_gpu_database_url(url)
