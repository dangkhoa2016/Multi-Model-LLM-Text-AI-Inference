"""Read-only provider billing audit; subprocess and provider JSON are mocked."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from scripts.operations.gpu_billing_audit import main


def test_provider_billing_report_is_explicitly_not_a_hard_spend_limit(monkeypatch, capsys):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "metered_cost": "0.45918473",
                "metered_cost_breakdown": {"deployed_apps": "0.2"},
            }),
        )

    monkeypatch.setattr("scripts.operations.gpu_billing_audit.subprocess.run", fake_run)
    args = ["--environment", "private-gpu-test", "--month", "2026-11"]
    assert main(args) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["metered_cost_usd"] == "0.45918473"
    assert data["final_invoice_verified"] is False
    assert data["provider_hard_stop_enforced_by_this_script"] is False
    assert data["status"] == "report_only"
    assert calls[0][0] == [
        "modal", "environment", "billing", "summary",
        "private-gpu-test", "--for", "2026-11", "--json",
    ]
    assert calls[0][1]["timeout"] == 40


def test_provider_billing_warning_threshold_is_not_a_hard_cap(monkeypatch, capsys):
    monkeypatch.setattr(
        "scripts.operations.gpu_billing_audit.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0, stdout='{"metered_cost":"2.10"}',
        ),
    )
    assert main([
        "--environment", "private-gpu-test", "--month", "2026-11",
        "--warn-usd", "2.00",
    ]) == 3
    record = json.loads(capsys.readouterr().out)
    assert record["warning_threshold_reached"] is True
    assert record["provider_hard_stop_enforced_by_this_script"] is False


@pytest.mark.parametrize("raw", [
    '{}', '{"metered_cost":null}', '{"metered_cost":"NaN"}',
    '{"metered_cost":"Infinity"}', '{"metered_cost":"-1"}',
    '{"metered_cost":{}}', "not json",
])
def test_billing_audit_fails_closed_for_untrusted_provider_values(
    monkeypatch, capsys, raw,
):
    monkeypatch.setattr(
        "scripts.operations.gpu_billing_audit.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout=raw),
    )
    assert main(["--environment", "private-gpu", "--month", "2026-11"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "provider_billing_unavailable"


def test_billing_audit_never_echoes_provider_stderr(monkeypatch, capsys):
    private = "PROVIDER_PRIVATE_ERROR_SENTINEL"
    monkeypatch.setattr(
        "scripts.operations.gpu_billing_audit.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=1, stdout="", stderr=private,
        ),
    )
    assert main(["--environment", "private-gpu", "--month", "2026-11"]) == 2
    assert private not in capsys.readouterr().out


@pytest.mark.parametrize("warning", ["NaN", "-0.1", "0", "Infinity"])
def test_billing_audit_rejects_unsafe_thresholds(warning):
    with pytest.raises(SystemExit) as exc:
        main([
            "--environment", "private-gpu", "--month", "2026-11",
            "--warn-usd", warning,
        ])
    assert exc.value.code == 2
