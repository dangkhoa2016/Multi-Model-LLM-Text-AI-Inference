from __future__ import annotations

import pytest
from pydantic import ValidationError

from multi_model_llm_text_ai_inference.schemas import validate_structured_output


def query_plan():
    return {
        "schema_version": "finance_query_plan_v1", "intent": "filter_transactions",
        "filters": {"kind": "expense", "from_date": "2026-10-01", "to_date": "2026-10-31",
                    "tag_keys": ["food"], "amount_min": "200000", "amount_min_inclusive": False},
        "sort": {"field": "amount", "direction": "desc"},
        "limit": 100, "requires_clarification": False,
    }


def test_plan_validation_preserves_exclusive_lower_bound():
    result = validate_structured_output("finance_query_plan_v1", query_plan())
    assert result["filters"]["amount_min"] == "200000"
    assert result["filters"]["amount_min_inclusive"] is False


@pytest.mark.parametrize("mutation", [
    lambda x: x["filters"].update({"sql": "SELECT * FROM users"}),
    lambda x: x["filters"].update({"amount_min": "2e5"}),
    lambda x: x["filters"].update({"amount_min_inclusive": None}),
    lambda x: x["filters"].update({"from_date": "2026-11-01"}),
    lambda x: x.update({"limit": 300}),
    lambda x: x.update({"intent": "execute_sql"}),
    lambda x: x.update({"tool": "delete_ledger"}),
])
def test_query_plan_rejects_unsafe_inputs(mutation):
    data = query_plan()
    mutation(data)
    with pytest.raises(ValidationError):
        validate_structured_output("finance_query_plan_v1", data)


def test_report_scope_is_restricted():
    base = {
        "schema_version": "finance_report_plan_v1",
        "period": {"from_date": "2026-10-01", "to_date": "2026-10-31"},
        "metrics": ["income", "expense", "net"], "scope": "confirmed_effective",
        "formats": ["table", "narrative"],
    }
    assert validate_structured_output("finance_report_plan_v1", base)["scope"] == "confirmed_effective"
    with pytest.raises(ValidationError):
        validate_structured_output("finance_report_plan_v1", {**base, "scope": "all_drafts"})
    with pytest.raises(ValidationError):
        validate_structured_output("finance_report_plan_v1", {**base, "formats": ["sql"]})


def test_unknown_schema_rejected():
    with pytest.raises(ValueError):
        validate_structured_output("execute_shell_v1", {})


def test_query_plan_requires_genuine_boolean_and_no_clarified_filters():
    data = query_plan()
    data["requires_clarification"] = "false"
    with pytest.raises(ValidationError):
        validate_structured_output("finance_query_plan_v1", data)
    data["requires_clarification"] = True
    with pytest.raises(ValidationError):
        validate_structured_output("finance_query_plan_v1", data)


def test_query_plan_dates_must_be_iso_strings():
    data = query_plan()
    data["filters"]["from_date"] = 1790812800
    with pytest.raises(ValidationError):
        validate_structured_output("finance_query_plan_v1", data)
