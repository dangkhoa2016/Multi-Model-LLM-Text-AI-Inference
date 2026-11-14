# Kế hoạch truy vấn tài chính — Tiếng Việt

[English](FINANCE_QUERY_PLANS.md)

`finance_query_plan_v1` chỉ là **dữ liệu đề xuất**, không phải SQL/Ruby/tool để thực thi. `validate_structured_output` từ chối field lạ. Rails phải validate lại và resolve Tag theo **workspace hiện tại** rồi mới dùng ActiveRecord/query builders đã được kiểm thử.

Ví dụ "chi thực phẩm **lớn hơn** 200.000 đồng" (không bao gồm đúng 200.000):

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

`amount_min_inclusive=true` nghĩa là **lớn hơn hoặc bằng**; nếu có amount nhưng thiếu boolean inclusive/exclusive phải từ chối. Amount là chuỗi decimal không âm. Date phải đủ hai đầu; yêu cầu mơ hồ phải hỏi lại, không bịa ngày. `tag_keys` chỉ là gợi ý, Rails cần kiểm quyền Tag. Giới hạn tối đa 200 hàng. Không cho phép SQL, arbitrary joins, ghi/sửa ledger hay workspace ID từ model.

`finance_report_plan_v1`: `period`, `compare_period`, metrics `income|expense|net|transaction_count|tag_breakdown|daily_trend|monthly_trend`, `group_by=day|month|tag`, `scope=confirmed_effective`, formats `table|chart|csv|narrative`. Kỳ ISO date tối đa 3.653 ngày. PDF do Rails tạo riêng.

Đã đối chiếu source Rails: `Finance::DateRangeFilter.for_params` cố định kỳ, `Finance::TagFilter` dùng `EXISTS` tránh nhân dòng, `Finance::TagAmountProjection` chỉ tính tiền một lần khi có Tag trực tiếp hoặc item-level, `Finance::ReportsController` dùng `effective_confirmed` và BigDecimal. Không cộng trực tiếp transaction amount thêm một lần vào tổng item-level. OCR chưa được con người xác nhận không phải dữ liệu confirmed. Gateway không có quyền vào DB Rails.
