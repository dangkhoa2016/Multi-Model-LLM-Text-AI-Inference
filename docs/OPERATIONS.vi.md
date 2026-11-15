# Vận hành — CPU gateway

[English](OPERATIONS.md) · [Bảo mật](SECURITY.vi.md) · [Thay token](TOKEN_ROTATION.vi.md)

`GET /health` chỉ kiểm tra CPU gateway và `GET /v1/models` trả metadata model **mức cấu hình**. Cả hai không xác nhận GPU đã sẵn sàng. Landing song ngữ tại `GET /` hoặc `GET /?lang=vi` không tải script ngoài hoặc kích hoạt GPU.

`GET /v1/ops/metrics` cần Bearer **owner**. Token client hợp lệ bị trả HTTP 404. Response chứa số job theo trạng thái trong database và các bộ đếm HTTP **nội bộ process**: nhóm route, status, lý do từ chối và thống kê latency. Đây không phải số GPU job toàn hệ thống; bộ đếm HTTP reset khi process restart. Muốn theo dõi lâu dài cần lưu metrics vào nơi riêng tư.

Các giới hạn local: `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (mặc định `120`) và `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (mặc định `2000`). Request công khai lẫn `/v1/*` đều bị tính vào giới hạn **trước xác thực**; vượt mức trả HTTP 429 với `Retry-After: 60`. Token sai có hạn mức riêng: ba lần trong năm phút sẽ khóa peer 900 giây. Client cần tôn trọng `Retry-After` thay vì retry liên tục.

Bật `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` để ghi audit metadata tối thiểu qua application logger ở mức INFO. `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (mặc định `120`) giới hạn số bản ghi; xem `audit_events_dropped` khi vượt mức. Log không chứa Bearer token, client ID, đường dẫn URL nguyên bản, raw prompt, request ID hoặc dữ liệu tài chính. Người quản trị phải cấu hình INFO log collection, bảo vệ nơi lưu và chính sách retention. Khi chạy nhiều replica phải theo dõi thêm ở lớp nhà cung cấp/edge.

## Phục hồi request an toàn

Nếu mất response POST, dùng `GET /v1/jobs/by-request/{request_id}` với token của **chính client đã gửi**. Kiểm tra `completed`/`indeterminate` trước khi xử lý. POST lại cùng idempotency key và payload không tạo job lần nữa. Tuyệt đối không tự retry GPU khi kết quả thực thi chưa xác định. Không xóa job queued/uncertain để giải phóng quota khi chưa review sự cố.

## Thay token không cần GPU

Dùng [script thay token offline](TOKEN_ROTATION.vi.md), mặc định dry-run. Script chỉ sửa `.env` riêng tư, không thay Modal Secret hoặc restart app. Thay owner token có thể làm gián đoạn request; client token có bước stage/finalize để giữ cùng client ID. Người quản trị cần đưa cấu hình mới vào đúng environment rồi nghiệm thu authenticated GET trước khi hủy credential cũ.

## Giới hạn vận hành

Chưa triển khai GPU schedule, worker pool, Redis limiter phân tán, automatic retry hoặc cost telemetry. Chỉ số GPU/token/CPU chưa đo trả `null`. SQLite chỉ dành cho mock local một process; cần nghiệm thu concurrency PostgreSQL và distributed quota trước khi mở rộng CPU gateway. Khi triển khai GPU về sau phải cấu hình spending limits ở cấp nhà cung cấp.

## Quota bền vững và công cụ vận hành PostgreSQL

Gateway sử dụng các bộ đếm theo giao dịch PostgreSQL cho **jobs/ngày, model-runs/ngày và polling GET/phút theo client**. Model lock dùng chung để hạn chế pending runs của cùng model giữa nhiều client. Các hạn mức mặc định: `100` jobs/ngày, `200` model runs/ngày, `120` lần polling/phút, `20` pending runs/model. Jobs/phút tiếp tục dùng khoảng thời gian trượt. Khi giao dịch bị từ chối, quota không bị ghi nhận. Đây là hạn mức logic, **không phải giới hạn hóa đơn Modal**.

Trạng thái run phân biệt `queued`, `dispatching`, `running`, `dispatch_uncertain`, `execution_uncertain`, `failed`, `completed`. `claim_token` bảo vệ start/finish; chỉ được retry thủ công cho lượt chạy **thất bại đã xác nhận** mới nhất, mặc định tối đa hai lượt. Không tự động gửi lại khi trạng thái chưa xác định. Worker cũ với claim token hợp lệ vẫn có thể xác nhận hoàn tất sau khi phân loại uncertain.

CLI dưới đây chỉ truy cập PostgreSQL qua URL riêng tư; mặc định **dry-run**, không spawn worker, không in prompt/token/client ID:

```bash
PYTHONPATH=src python scripts/operations/jobs.py snapshot
PYTHONPATH=src python scripts/operations/jobs.py reconcile
PYTHONPATH=src python scripts/operations/jobs.py purge --retention-days 90
# Chỉ khi người quản trị chủ động đồng ý:
PYTHONPATH=src python scripts/operations/jobs.py reconcile --apply
PYTHONPATH=src python scripts/operations/jobs.py purge --retention-days 90 --apply
```

`reconcile --apply` chỉ gắn trạng thái uncertain cho run quá hạn; **không retry**. `purge --apply` chỉ xóa job cũ có **tất cả** lượt chạy kết thúc rõ ràng. Sao lưu dữ liệu trước khi purge; không xóa run uncertain chỉ để nhường quota. Không bật schedule định kỳ. `GET /v1/ops/metrics` dành riêng cho owner bao gồm số liệu trạng thái từ DB và thống kê HTTP cục bộ; không cung cấp hóa đơn GPU thực tế. Ngân sách GPU ước tính chỉ nên bổ sung khi có worker GPU được phê duyệt và nghiệm thu riêng.
