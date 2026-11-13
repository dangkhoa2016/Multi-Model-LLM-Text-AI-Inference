from __future__ import annotations

from uuid import uuid4

from conftest import auth


def benchmark():
    return {
        "request_id": str(uuid4()), "purpose": "comparison",
        "models": ["ornith_1_5_35b_a3b", "nanbeige4_3_33b"],
        "messages": [{"role": "user", "content": "Compare these choices"}],
        "response_format": {"type": "text"}, "model_config": {"max_output_tokens": 512},
        "model_configs": {"ornith_1_5_35b_a3b": {"max_output_tokens": 1024}},
        "opt_in": True, "max_gpu_seconds": 120,
    }


def test_per_model_overrides_are_saved_but_mock_only(client):
    data = benchmark()
    data["model_config"]["temperature"] = 0.7
    result = client.post("/v1/jobs/benchmarks", headers=auth(), json=data)
    assert result.status_code == 202
    records = {run["model_used"]: run for run in result.json()["runs"]}
    assert records["ornith_1_5_35b_a3b"]["effective_model_config"]["max_output_tokens"] == 1024
    assert records["nanbeige4_3_33b"]["effective_model_config"]["max_output_tokens"] == 512
    assert all(r["mock"] for r in records.values())
    assert records["ornith_1_5_35b_a3b"]["effective_model_config"]["temperature"] == 0.7
    assert records["nanbeige4_3_33b"]["effective_model_config"]["temperature"] == 0.7


def test_unknown_model_override_rejected_before_submission(client):
    data = benchmark()
    data["model_configs"] = {"not-selected": {"max_output_tokens": 1024}}
    assert client.post("/v1/jobs/benchmarks", headers=auth(), json=data).status_code == 422


def test_unknown_parameter_rejected_for_one_model(client):
    data = benchmark()
    data["model_configs"]["ornith_1_5_35b_a3b"]["enable_internet"] = True
    assert client.post("/v1/jobs/benchmarks", headers=auth(), json=data).status_code == 422
