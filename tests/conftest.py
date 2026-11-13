from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient

from multi_model_llm_text_ai_inference.api import create_api
from multi_model_llm_text_ai_inference.config import Settings

OWNER = "owner-private-test-token-0123456789"
CLIENT_A = "client-A-private-test-token-123456"
CLIENT_B = "client-B-private-test-token-123456"


@pytest.fixture
def client():
    hashes = {"client_a": (hashlib.sha256(CLIENT_A.encode()).hexdigest(),),
              "client_b": (hashlib.sha256(CLIENT_B.encode()).hexdigest(),)}
    settings = Settings(owner_token=OWNER, client_key_hashes=hashes)
    with TestClient(create_api(settings)) as connected:
        yield connected


def auth(token=OWNER):
    return {"Authorization": f"Bearer {token}"}
