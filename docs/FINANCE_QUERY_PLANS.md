# Finance query plans — English

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](FINANCE_QUERY_PLANS.vi.md)


`finance_query_plan_v1` is **data only**, not SQL, Ruby, or a callable tool. The gateway's `validate_structured_output(schema_id, value)` uses strict Pydantic models, forbidding unknown keys. Rails must independently revalidate, resolve tag keys **within the current authenticated workspace**, and execute only reviewed ActiveRecord/query builders.

Example ("expenses above 200,000", **exclusive** bound):

```json
{
  "schema_version": "finance_query_plan_v1",
  "intent": "filter_transactions",
  "filters": {
    "kind": "expense", "from_date": "2026-10-01", "to_date": "2026-10-31",
    "tag_keys": ["food"], "amount_min": "200000", "amount_min_inclusive": false
  },
  "sort": {"field": "amount", "direction": "desc"},
  "limit": 100, "requires_clarification": false
}
```

For an inclusive bound use `amount_min_inclusive=true`. An amount boundary with missing inclusivity is rejected. Decimal amounts are non-negative strings, not floats. Each date range must have both bounds; if a prompt is ambiguous, the model must request clarification, never invent a date. Tag strings are symbolic suggestions and can be rejected by Rails. This contract deliberately does not accept arbitrary joins, table names, SQL, write operations, cross-workspace IDs, or ledger mutation. Maximum query limit is 200.

`finance_report_plan_v1` permits only `period`, optional `compare_period`, metrics `income|expense|net|transaction_count|tag_breakdown|daily_trend|monthly_trend`, group_by `day|month|tag`, `scope=confirmed_effective`, and formats `table|chart|csv|narrative`. Periods are ISO dates, max 3,653 days. PDF is a separate Rails feature, not a model-generated file.

Rails integration requirements (not independently verified in this repository): the consuming application must resolve date ranges and tag filters within the authenticated workspace, prevent duplicate transactions when matching tags, allocate direct and item-level amounts only once, and compute confirmed totals using precise decimal arithmetic. The gateway contains no Rails source or database credentials. Validate these rules against the exact Rails application revision before production integration; do not treat illustrative class names from other projects as evidence. OCR transcription is not authoritative until human confirmation.
