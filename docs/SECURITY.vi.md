# Bảo mật API và quyền riêng tư

> 🌐 Language / Ngôn ngữ: [English](SECURITY.md) | **Tiếng Việt**


## Bảo vệ request

- Các endpoint `/v1/*` riêng tư yêu cầu owner Bearer token hoặc token của từng client được so sánh với SHA-256 digest. **Chỉ** `GET /v1/models` trong `/v1/*` là công khai; `GET /`, `/docs/api`, `/health` cũng công khai và không kích hoạt GPU.
- Endpoint **công khai/ẩn danh** vẫn được bảo vệ bằng số request theo ASGI peer và toàn deployment hosted (toàn process khi offline) (mặc định `120` và `2000` request/phút). Endpoint riêng tư xác thực trước: token hợp lệ không bị trừ hạn mức public. Token sai vẫn chịu cơ chế lockout theo peer. Các giới hạn public không chặn inference đã xác thực.
- Độc lập với rate limit, **ba token sai trong năm phút** sẽ khóa ASGI peer **900 giây**, kể cả khi sau đó token hợp lệ. Bảng peer bị giới hạn dung lượng và không loại bỏ các peer đang bị khóa để nhường chỗ. Không tin `X-Forwarded-For` tự khai báo; cần cấu hình trusted proxy tại lớp ingress.
- Token dài 24–1024 ký tự ASCII in được. Danh sách digest SHA-256 từng client dùng `LLM_TEXT_CLIENT_KEY_HASHES_JSON={"rails_client":["64-ký-tự-sha256-chữ-thường"]}`. Digest trùng giữa các client hoặc trùng với owner khiến gateway từ chối khởi động.
- Middleware xác thực trước khi đọc body POST; không áp trần kích thước body HTTP cho text inference đã xác thực. Lỗi validation không kèm nội dung gốc; model option sai bị từ chối với HTTP 422. Không chấp nhận `client_id` do client tự khai báo.
- Quyền đọc job và phục hồi qua `request_id` chỉ thuộc client ID đã xác thực. Owner không tự xem được job client khác; endpoint metrics chỉ dành cho owner.

## Audit truy cập và metrics vận hành

`GET /v1/ops/metrics` chỉ dành cho owner. Ngoài số lượng job trong DB, response trả thống kê có số nhóm cố định theo tiến trình: `http_requests_total`, `http_status_counts`, `route_counts`, `pre_route_rejection_reasons`, latency HTTP trung bình/cao nhất quan sát được, uptime và `audit_events_dropped`. Đây **không phải** số lượng GPU jobs toàn hệ thống hay metrics đồng bộ giữa các replica. Số liệu HTTP mất khi process restart. Request gọi metrics chỉ được đếm sau khi kết xuất response.

Access audit được bật tùy chọn, chỉ ghi **nhóm route cố định**, HTTP method, status, thời gian đã giới hạn và mã từ chối cố định; không ghi URL nguyên bản, client ID, nội dung tài chính, token, prompt, request ID, hash hay thông điệp exception tùy ý. Bật `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` và cấu hình application logging ở mức INFO để lưu sự kiện. Biến `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` hạn chế số bản ghi; phần vượt mức chỉ cộng vào bộ đếm. Đây không phải audit storage chống sửa đổi hoặc đạt chuẩn compliance. Chỉ lưu log ở nơi riêng tư có chính sách retention.

Gateway đặt `Cache-Control: no-store` cho `/v1/*` và thêm các security headers như `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, CSP hạn chế. Nhà vận hành vẫn phải tự cấu hình HTTPS, trusted proxy, rà soát CSP và thời gian lưu logs.

## Bảo vệ dùng chung cho gateway

Gateway hosted yêu cầu `LLM_TEXT_REDIS_URL` với TLS xác minh chứng chỉ và cùng `LLM_TEXT_REDIS_NAMESPACE`. Lua atomic dùng thời gian Redis server để giới hạn request công khai theo sliding window và khóa peer trên mọi replica. Redis chỉ lưu digest peer và bộ đếm có TTL; không lưu prompt hay bearer token. Dùng instance riêng hoặc namespace cô lập, không cho eviction xóa key bảo vệ đang hoạt động và giữ state khi thay replica. Nếu backend mất kết nối, startup từ chối hoặc request trả HTTP 503 đã ẩn dữ liệu nhạy cảm, không chuyển về local.

Mock offline không cần Redis và dùng guard trong bộ nhớ. HTTP metrics, audit và in-flight accounting vẫn theo process, không áp quota inference đã xác thực. Giới hạn container là cấu hình deploy. Trước khi tăng replica, xác minh danh tính qua ingress thực, chính sách Redis, số kết nối database và autoscaler.

## Phạm vi và giới hạn

Rate limit và lockout hosted phối hợp qua Redis; guard offline không dùng chung. Không định tuyến traffic production vào chế độ offline. PostgreSQL dùng transaction lock để bảo vệ quyền sở hữu job, claim fencing và idempotency mà không áp quota admission theo ngày. Workflow CI có các bài kiểm thử nhiều process trên PostgreSQL thật về idempotency và admission job. Các bài test này **chưa chứng minh** vận hành nhiều replica Modal, sức chịu tải production hoặc mọi tình huống lỗi khi truy cập đồng thời. SQLite chỉ dành cho local một process. Chưa có GPU reservation, worker lease, heartbeat hay hạn mức thanh toán cấp workspace.

CPU mock không lưu raw prompt; kết quả chỉ là dữ liệu giả lập. Các chuỗi `model_config.stop` do người dùng cung cấp được validate và tham gia đối chiếu hash định danh request, nhưng không lưu trong `runs.config_json` hoặc trả về trong phản hồi job, vì có thể chứa nội dung nhạy cảm mà mock engine không dùng. Đây là cách **giảm lưu trữ dữ liệu, không phải mã hóa**. Nhà vận hành phải bảo vệ database, truy cập, đường truyền, backup và logs. Các dòng dữ liệu cũ không tự được xóa sạch; retention job cần thao tác thủ công, **không có TTL 90 ngày tự động** và cleanup không xóa job đang hoạt động hoặc có trạng thái không rõ. Inference thật với dữ liệu nhạy cảm cần rà soát riêng về đường truyền, lưu trữ, mã hóa và execution fencing. Chi phí do người vận hành quyết định; ứng dụng không áp trần ngân sách. Không thực thi SQL/Ruby sinh bởi model; luôn kiểm tra lại bộ lọc trong Rails theo workspace được xác thực, giao dịch confirmed và logic Tag projection.

**Lưu kết quả hoàn tất:** Cả CPU mock giả lập và GPU thật đều ghi kết quả vào `runs.result_json` và chỉ số đo vào `runs.metrics_json`. Với GPU riêng, các bản ghi nằm trong một PostgreSQL dùng chung đã cấu hình; kết quả có thể chứa văn bản nhạy cảm, kể cả phần prompt được model lặp lại. Không lưu trực tiếp trường raw prompt. Hiện chưa có mã hóa kết quả ở tầng ứng dụng hoặc TTL tự động xóa những bản ghi này. Cần bảo vệ quyền truy cập, đường truyền, database và backup; chỉ dùng dữ liệu giả lập cho tới khi chính sách lưu trữ và xử lý dữ liệu nhạy cảm được rà soát riêng.

Đây là mã nguồn **tự triển khai**, không phải hệ thống xác thực doanh nghiệp, sản phẩm SaaS đa tenant hoàn chỉnh, chứng nhận bảo mật hoặc bảo đảm chi phí GPU.

## Các biện pháp tăng cường CPU gateway

**Trusted proxy chỉ bật khi cấu hình rõ ràng** bằng `LLM_TEXT_TRUSTED_PROXY_CIDRS` (danh sách CIDR phân cách dấu phẩy; mặc định rỗng). Chỉ bật khi đã xác minh socket peer thực sự thuộc proxy cho phép, proxy đó **ghi đè hoặc nối thêm** `X-Forwarded-For`, và ASGI server không tự thay đổi `scope["client"]` theo header. Gateway chọn địa chỉ IP không tin cậy đầu tiên từ phía bên phải của chuỗi proxy hợp lệ; header thiếu, không hợp lệ, quá dài hoặc lặp sẽ dùng địa chỉ socket peer. Các request đi trực tiếp từ peer không tin cậy không được dùng forwarding header. Uvicorn local đã đặt `proxy_headers=False`. Chưa kiểm chứng cách Modal quản lý ASGI/proxy ở môi trường live; **không bật trusted proxy trên Modal** nếu chưa đánh giá ingress riêng được cấp phép. Nhiều người chung NAT/proxy vẫn có thể chịu lockout theo IP; địa chỉ IP không phải danh tính người dùng.

**HTTP in-flight** chỉ dùng cho metrics. Các biến in-flight cũ được giữ để tương thích, không còn từ chối request dựa trên số lượng đang xử lý. Owner metrics có `http_inflight_current`, `http_inflight_peak`, `http_inflight_rejected`. Đây là chỉ số **trong từng tiến trình CPU gateway**, không phải concurrency giữa nhiều replica hoặc GPU. Slot ASGI được giữ đến khi gửi xong HTTP response, kể cả streaming; nhưng không giới hạn các công việc nền tách rời, xử lý backend sau response, số socket hay chi phí container Modal.

**Timeout khi đọc body**: `LLM_TEXT_REQUEST_BODY_TIMEOUT_SECONDS` (mặc định 30 giây) giới hạn thời gian đọc body ở ứng dụng, trả HTTP 408 khi quá hạn. Ingress vẫn phải tự thiết lập timeout kết nối, header, idle và chống slowloris. Đây không phải timeout toàn bộ request; không được tùy tiện hủy hoặc POST lại các job có trạng thái dispatch không rõ.

**PostgreSQL**: cấu hình SQLAlchemy pool và timeout truy vấn/lock bằng `LLM_TEXT_POSTGRES_POOL_SIZE` (5), `LLM_TEXT_POSTGRES_MAX_OVERFLOW` (5), `LLM_TEXT_POSTGRES_POOL_TIMEOUT_SECONDS` (5), `LLM_TEXT_POSTGRES_STATEMENT_TIMEOUT_MS` (30000) và `LLM_TEXT_POSTGRES_LOCK_TIMEOUT_MS` (5000). Đây là **giá trị khởi điểm**, chưa phải thông số phù hợp nhà cung cấp được đo thực nghiệm. Lỗi pool timeout/operational được chuyển thành HTTP 503 không lộ thông tin nội bộ, kèm `Retry-After: 2`; client phải phục hồi bằng `request_id` cũ trước khi gửi lại. Tổng kết nối cần tính trên mọi gateway và worker đang dùng chung DB. Timeout truy vấn/lock có thể rollback transaction; dispatch không rõ kết quả vẫn cần reconciliation. SQLite local không đổi. Trước khi mở dịch vụ công khai phải kiểm thử DB outage/overload thực tế.

## Tính toàn vẹn schema PostgreSQL và bảo trì quota windows

Alembic revision `20261117_0002` tạo index `(model_id, status)` (ban đầu phục vụ kiểm tra pending capacity, hiện vẫn hữu ích cho truy vấn trạng thái) và index theo `bucket_start` cho bảng quota windows lịch sử. Khi khởi động, gateway kiểm tra bảng/cột, tên index, unique constraint và Alembic revision. Việc nâng cấp cần sao lưu và migration được phê duyệt; thiếu index hoặc sai revision sẽ bị từ chối. Migration chỉ tạo index và **không tự xóa dữ liệu**.

CLI `purge-windows` mặc định chỉ xem trước; cần `--apply` rõ ràng mới xóa một lô có giới hạn. Chỉ bucket quota đủ cũ theo ngưỡng 2–3650 ngày được phép xóa (mặc định bảy ngày; tối đa 1000 dòng mỗi lô theo mặc định). Bucket ngày hiện tại và hôm trước được giữ an toàn; không có schedule, API endpoint, worker, GPU hay thao tác Modal. Người vận hành phải xem xét retention policy và thời điểm migration/dọn dẹp trước khi áp dụng trên dữ liệu thật.

## Phục hồi thủ công run queued chưa từng được claim (CPU mock)

Dispatcher có thể lỗi sau khi job được lưu bền vững nhưng **trước khi** run được claim. Job vẫn ở trạng thái `queued` đến khi được đối soát; không còn chiếm quota pending run do ứng dụng đặt. Khi bắt được lỗi dispatcher, gateway ghi mã `CPU_DISPATCH_NOT_CLAIMED` lên các run còn chưa được claim. Mã này chỉ giúp chẩn đoán, **không đủ để tự kết luận** việc phục hồi là an toàn.

CLI cho người vận hành có cơ chế **xem trước trước khi apply, xử lý chính xác một run**. Run hợp lệ phải ở `queued`, không có claim token, thời điểm dispatch/bắt đầu/kết thúc, provider call ID, result hay metrics. Trạng thái job cha phải ổn định tối thiểu 300 giây theo `updated_at` (giới hạn cấu hình thấp nhất 60 giây). Khi chọn `--apply`, câu lệnh UPDATE có điều kiện trong PostgreSQL claim run theo cách nguyên tử, tránh hai người vận hành thực thi lại cùng một run. Thao tác sử dụng lại run đã được chấp nhận ban đầu, không tạo submission mới; admission hiện tại không tính quota job/model theo ngày.

Chức năng này **chỉ thực thi CPU mock local**. Không gọi Modal, không chạy GPU hoặc worker từ xa. Gửi lại HTTP request với idempotency key cũ không tự kích hoạt phục hồi. Run đã claim, `failed`, `dispatch_uncertain` hoặc `execution_uncertain` đều không đủ điều kiện. Phục hồi tác vụ inference/provider thực trong tương lai cần thiết kế durable outbox và execution fencing được review riêng; **không** xem CLI CPU-only hiện tại là cơ chế phục hồi inference production.

Xem lệnh dry-run và apply tại [Triển khai](DEPLOYMENT.vi.md). Bảo vệ kết nối database, phê duyệt từng run và không tự động chạy `--apply` hàng loạt.
