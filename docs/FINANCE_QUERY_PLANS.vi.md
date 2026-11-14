# Kế hoạch truy vấn tài chính — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](FINANCE_QUERY_PLANS.md) | **Tiếng Việt**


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

Yêu cầu tích hợp Rails (chưa được đối chiếu độc lập từ mã nguồn trong repository này): ứng dụng nhận kết quả phải xác minh khoảng ngày và Tag trong workspace đã xác thực, tránh nhân dòng khi lọc giao dịch, chỉ phân bổ số tiền một lần và tính tổng confirmed bằng số thập phân chính xác. Gateway không chứa mã Rails và không có quyền truy cập DB Rails. Cần kiểm chứng các quy tắc này trên đúng revision của ứng dụng Rails trước khi tích hợp production. Dữ liệu OCR chưa được người dùng xác nhận không phải dữ liệu authoritative.
