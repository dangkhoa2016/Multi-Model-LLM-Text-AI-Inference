# Architecture decision record / Quyết định kiến trúc

**Scope approval for source foundation:** The implementation plan is the authoritative proposal. Initial code implements CPU gateway, strict schemas, a registry of configured candidates, limited client authentication, mock jobs and a durable database foundation. This is **not approval of an actual GPU budget, model license, runtime or deployment target**.

**Chỉ phê duyệt thực hiện phần nền tảng:** Tài liệu kế hoạch là nguồn định hướng; mã nguồn triển khai gateway CPU, schema, candidate registry, auth, mock jobs và nền tảng database. Đây **không phải phê duyệt chi phí GPU, license, runtime hay địa chỉ deployment**.

Still pending operator decisions: PostgreSQL privacy retention, revision/manifest pinning, fully fenced distributed dispatch/reconciliation, cross-replica admission, external providers, alias default selection based on finance benchmark, Qwen hard-96-GiB trial and rollback acceptance.

Còn cần duyệt: TTL/privacy PostgreSQL, model revision/manifest, distributed dispatch/heartbeat/recovery, quota đa replica, provider bên ngoài, chọn alias dựa benchmark tài chính, Qwen RAM hard 96 GiB và rollback.
