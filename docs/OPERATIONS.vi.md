# Vận hành — CPU gateway

> 🌐 Language / Ngôn ngữ: [English](OPERATIONS.md) | **Tiếng Việt**


`GET /health` chỉ kiểm tra CPU gateway và `GET /v1/models` trả metadata model **mức cấu hình**. Cả hai không xác nhận GPU đã sẵn sàng. Landing song ngữ tại `GET /` hoặc `GET /?lang=vi` không tải script ngoài hoặc kích hoạt GPU.

`GET /v1/ops/metrics` cần Bearer **owner**. Token client hợp lệ bị trả HTTP 404. Response chứa số job theo trạng thái trong database và các bộ đếm HTTP **nội bộ process**: nhóm route, status, lý do từ chối và thống kê latency. Đây không phải số GPU job toàn hệ thống; bộ đếm HTTP reset khi process restart. Muốn theo dõi lâu dài cần lưu metrics vào nơi riêng tư.

Các giới hạn local: `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (mặc định `120`) và `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (mặc định `2000`). Bộ đếm trước xác thực chỉ áp dụng cho **route công khai/ẩn danh**, gồm `GET /health` và `GET /v1/models`. Route `/v1/*` riêng tư xác thực trước: Bearer hợp lệ **không bị trừ ngân sách request public**. Public traffic vượt ngưỡng trả HTTP 429 với `Retry-After: 60`. Token sai có khóa peer riêng: ba lần trong năm phút khóa 900 giây; peer đang khóa không thể vượt qua bằng token hợp lệ. Cần tôn trọng `Retry-After`. Đây không phải quota inference/polling đã xác thực.

Bật `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` để ghi audit metadata tối thiểu qua application logger ở mức INFO. `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (mặc định `120`) giới hạn số bản ghi; xem `audit_events_dropped` khi vượt mức. Log không chứa Bearer token, client ID, đường dẫn URL nguyên bản, raw prompt, request ID hoặc dữ liệu tài chính. Người quản trị phải cấu hình INFO log collection, bảo vệ nơi lưu và chính sách retention. Khi chạy nhiều replica phải theo dõi thêm ở lớp nhà cung cấp/edge.

## Phục hồi request an toàn

Nếu mất response POST, dùng `GET /v1/jobs/by-request/{request_id}` với token của **chính client đã gửi**. Kiểm tra `completed`, `dispatch_uncertain` và `execution_uncertain` trước khi xử lý. POST lại cùng idempotency key và payload không tạo job lần nữa. Tuyệt đối không tự retry GPU khi kết quả thực thi chưa xác định. Không xóa job queued/uncertain nhằm che giấu hoặc bỏ qua việc đối soát trạng thái thực thi chưa rõ.

## Thay token không cần GPU

Dùng [script thay token offline](TOKEN_ROTATION.vi.md), mặc định dry-run. Script chỉ sửa `.env` riêng tư, không thay Modal Secret hoặc restart app. Thay owner token có thể làm gián đoạn request; client token có bước stage/finalize để giữ cùng client ID. Người quản trị cần đưa cấu hình mới vào đúng environment rồi nghiệm thu authenticated GET trước khi hủy credential cũ.

## Giới hạn vận hành

Phạm vi hỗ trợ không bao gồm lịch GPU luôn chạy, pool GPU dùng chung, tự động retry hoặc số liệu chi phí USD đã xác minh. Các phép đo L40S được công bố phản ánh cấu hình runtime đã thử nghiệm. Theo dõi tính sẵn sàng, đánh giá chất lượng câu trả lời và đo thông lượng cùng chi phí riêng trên môi trường triển khai của bạn. Chỉ số chưa đo vẫn trả `null`. SQLite chỉ dành cho CPU mock local một process; cần xác minh Redis hosted, namespace chung, danh tính qua ingress, PostgreSQL pool và giới hạn container thực tế trước khi mở rộng gateway. Chi phí thực tế do nhà cung cấp tính, cần theo dõi ở tài khoản cloud.

## Quota bền vững và công cụ vận hành PostgreSQL

PostgreSQL dùng transaction và row lock để bảo vệ danh tính client, idempotency, claim model và phục hồi job; **không áp quota nhân tạo** cho jobs, model runs, polling đã xác thực, pending runs hay in-flight requests. Các bảng `quota-window`, index và env var legacy chỉ còn nhằm tương thích và dọn dữ liệu lịch sử; bộ đếm cũ **không chặn inference hiện tại**. Bảo vệ lưu lượng trước xác thực, khóa peer khi nhập token sai, giới hạn tài nguyên/transport và chi phí nhà cung cấp vẫn có hiệu lực.

Run đi qua claim queued → dispatching nguyên tử, bảo vệ start/finish bằng `claim_token`, phân biệt `dispatch_uncertain` với `execution_uncertain`. Timeout không cho phép tự chạy lại GPU khi outcome chưa rõ. Chỉ CPU mode cho retry POST với run thất bại mới nhất theo hợp đồng hiện hành; GPU mode từ chối retry route bằng HTTP 409. Các dispatcher GPU riêng đã có và chỉ bật chủ động; không phải ingress GPU công khai hoặc SLA production.

CLI dưới đây chỉ truy cập PostgreSQL qua URL riêng tư; mặc định **dry-run**, không spawn worker, không in prompt/token/client ID:

```bash
PYTHONPATH=src python scripts/operations/jobs.py snapshot
PYTHONPATH=src python scripts/operations/jobs.py reconcile
PYTHONPATH=src python scripts/operations/jobs.py purge --retention-days 90
PYTHONPATH=src python scripts/operations/jobs.py purge-windows --window-retention-days 7
# Chỉ khi người quản trị chủ động đồng ý:
PYTHONPATH=src python scripts/operations/jobs.py reconcile --apply
PYTHONPATH=src python scripts/operations/jobs.py purge --retention-days 90 --apply
PYTHONPATH=src python scripts/operations/jobs.py purge-windows --window-retention-days 7 --batch-limit 1000 --apply
```

`reconcile --apply` chỉ phân loại run quá hạn thành uncertain; **không retry**. `purge --apply` chỉ xóa job cũ có **toàn bộ** lượt chạy kết thúc rõ ràng. `purge-windows --apply` chỉ dọn quota bucket cũ theo ngưỡng 2–3650 ngày và từng lô giới hạn (mặc định bảy ngày, 1000 dòng). Các lệnh không tự chạy; phải xem trước kết quả và sao lưu PostgreSQL trước khi xóa. Không xóa run uncertain để bỏ qua việc điều tra một execution chưa được đối soát. Alembic revision cần dùng là `20261212_0004`; migration trước đó `20261117_0002` chỉ bổ sung index, không xóa dữ liệu. Không bật schedule định kỳ. `GET /v1/ops/metrics` dành riêng cho owner bao gồm số liệu trạng thái từ DB và thống kê HTTP cục bộ; không cung cấp hóa đơn GPU thực tế. Dùng hóa đơn của nhà cung cấp để xác định chi phí USD thực tế; đo thông lượng đồng thời và tính sẵn sàng theo tải công việc của bạn.

## Theo dõi hàng đợi và chi phí

Lấy mẫu `oldest_job_with_queued_run_seconds` và `uncertain_run_count` từ `GET /v1/ops/metrics` với token owner hoặc lệnh `jobs.py snapshot`. Chỉ số đầu tính tuổi job cũ nhất còn attempt trong hàng đợi, gồm cả job được thử lại, nên không phải thời gian đợi của riêng attempt đó. Giá trị là `null` khi hàng đợi trống. Chỉ số sau đếm các run đang ở hai trạng thái chưa rõ. Cả hai là số đo tại thời điểm lấy mẫu, không phải bộ đếm sự kiện tích lũy. Cảnh báo khi tuổi hàng đợi vượt mục tiêu vận hành hoặc số run chưa rõ tiếp tục tăng. Đối chiếu worker/provider và xem trước `jobs.py reconcile` trước khi áp dụng.

Đặt thời hạn giữ kết quả phù hợp với thời gian client cần tra cứu hoặc đối chiếu idempotency. Xem trước `jobs.py purge --retention-days 90`, kiểm tra bản sao lưu và chỉ thực thi với `--apply` trong lịch bảo trì do bạn quản lý. Với GPU, đặt cảnh báo hoặc giới hạn chi phí nếu nhà cung cấp hỗ trợ, và kiểm tra số worker đang hoạt động cùng chi phí thực tế trước khi mở rộng tải. Đặt giới hạn truy cập tập trung ở lớp ingress nếu dùng nhiều gateway.
