# Kiến trúc — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](ARCHITECTURE.md) | **Tiếng Việt**


```mermaid
flowchart TD
    C["Client tin cậy: curl, notebook, ứng dụng"] --> G["FastAPI Gateway: xác thực, idempotency, định tuyến"]
    G --> M["CPU mock: giả lập, mặc định"]
    G -.-> S[("SQLite cục bộ")]
    G -.-> P[("PostgreSQL: job ledger dùng chung")]
    subgraph W["GPU riêng trên Modal"]
        Q["Qwen - Strata"]
        O["Ornith - llama.cpp"]
        N["Nanbeige - llama.cpp"]
        U["Muse - llama.cpp"]
    end
    G --> Q
    G --> O
    G --> N
    G --> U
    Q -.-> P
    O -.-> P
    N -.-> P
    U -.-> P
```

Mã nguồn hiện tại triển khai **gateway suy luận đa model, bảo mật và vòng đời job bền vững**. FastAPI phục vụ GET công khai, job có Bearer token và model alias. SQLAlchemy lưu trạng thái/owner/idempotency/prompt SHA/config SHA. Kết quả inference hoàn tất được lưu bền vững ở `runs.result_json`, còn metrics ở `runs.metrics_json`: kết quả CPU mock giả lập trong SQLite cục bộ (hoặc PostgreSQL đã cấu hình), và văn bản do GPU thật sinh ra trong PostgreSQL riêng dùng chung. **Không lưu trực tiếp trường raw prompt trong job record**, nhưng model có thể lặp lại nội dung người dùng trong câu trả lời đã lưu. Kết quả mock có nhãn `synthetic` rõ ràng. Chưa có mã hóa kết quả ở tầng ứng dụng hoặc TTL tự động cho kết quả job; xem [Bảo mật](SECURITY.vi.md).

Môi trường CPU riêng dùng một Modal App, FastAPI CPU Gateway, PostgreSQL và worker CPU mock từ xa tùy chọn. Triển khai GPU L40S riêng dùng worker và volume trọng số theo cấu hình model, nhưng **chỉ một PostgreSQL dùng chung** để lưu job. Endpoint `/health` kiểm tra CPU Gateway; scheduler production và heartbeat của worker từ xa vẫn chưa được nghiệm thu.

Ở mode chuẩn `modal`, catalog công khai `GET /v1/models` phản ánh `LLM_TEXT_ENABLED_MODELS`, gồm tối đa bốn model chính. Mock và mode tương thích cũ giữ danh mục ba ID. Gateway định tuyến theo trường JSON `model`, lưu định danh worker (môi trường/app/function) của từng lượt thực thi, dùng một PostgreSQL. Client gửi lịch sử hội thoại riêng cho từng model; không có bộ nhớ hội thoại bền vững phía server. Bốn model chuẩn dùng Strata (Qwen UD-IQ4_XS) hoặc llama.cpp (Ornith, Nanbeige và Muse Q8_0). Biên bản E2E riêng chỉ áp dụng cho cấu hình được ghi nhận, không phải mọi deployment. Xem [danh mục model](MODEL_CATALOG.vi.md) để đối chiếu artifact/runtime và [phạm vi kiểm chứng](VALIDATION.vi.md) để hiểu giới hạn bằng chứng. Alias `finance_assistant` chỉ là ví dụ kỹ thuật, không phải gợi ý model theo chất lượng.

Gateway trực tiếp gửi yêu cầu đến worker GPU theo model; PostgreSQL lưu trạng thái và quyền thực thi, không phải bộ điều phối GPU. Gateway và worker cùng dùng job ledger để đối chiếu idempotency, claim fencing và kết quả. Runtime trong container có thể được tái sử dụng khi worker còn hoạt động; không bảo đảm mọi request đều warm. Xem [độ tin cậy](#vòng-đời-job-và-khôi-phục) và [benchmark](BENCHMARK.vi.md).

Rails chịu trách nhiệm user/workspace authorization, xác minh Tags, ActiveRecord filter, BigDecimal reports và correction semantics. Text API **không** có credentials hay truy cập DB tài chính; OCR là dịch vụ độc lập và dữ liệu OCR chưa xác nhận không trở thành ledger confirmed.

## Quyết định thiết kế và giới hạn

- SQLite chỉ dùng cục bộ với một process. PostgreSQL điều phối thực thi bền vững và quyền sở hữu; dữ liệu quota-window cũ chỉ phục vụ tương thích, không giới hạn admission.
- Gateway hosted dùng Redis chung cho rate limit công khai và khóa xác thực; PostgreSQL vẫn lưu job bền vững. GPU worker không nhận Redis credential. Giới hạn container cấu hình khi deploy.
- Trước khi mở deployment, kiểm tra giấy phép và revision model/runtime, ngân sách tính toán, backup, retention, ingress tin cậy, bảo vệ phân tán trước xác thực và rollback. Xem [triển khai](DEPLOYMENT.vi.md) và [bảo mật](SECURITY.vi.md).
- Kiểm tra runtime GPU có phạm vi cụ thể, không bảo đảm chất lượng tổng quát hay production readiness.

## Vòng đời job và khôi phục

CPU: lưu metadata job bền vững bằng PostgreSQL/SQLite, owner, `request_id`, idempotency key, SHA và model ID đã resolve. Ràng buộc unique `(client_id, request_id)` và `(client_id, idempotency_key)` chống tạo lại job. Truy vấn bằng request ID giúp phục hồi khi mất POST acknowledgment. PostgreSQL dùng row lock client/model để bảo vệ idempotency và claim, không áp quota sử dụng; SQLite local phải chạy một process. Worker mock có claim/start/finish được bảo vệ bằng `claim_token`; chưa có heartbeat lease cho worker từ xa.

GPU riêng dùng claim fencing và định danh job bền vững trên một PostgreSQL dùng chung, không áp quota admission theo ngày ở ứng dụng. Heartbeat/lease của worker từ xa, ngân sách USD thực và hủy an toàn vẫn chưa nghiệm thu. Xem [phạm vi kiểm chứng](VALIDATION.vi.md) cho kết quả nghiệm thu. CPU đã có attempt records, CAS fencing, trạng thái uncertain, reconcile theo thao tác operator và retention chỉ với job kết thúc; không tự retry khi kết quả bất định.

## Vòng đời run bền vững trên CPU

PostgreSQL khóa hàng client trước, sau đó khóa các hàng model theo thứ tự cố định. Mỗi attempt có khóa duy nhất `(job_id, model_id, attempt_count)`, `claim_token`, thời điểm dispatch/start và mã gọi provider nếu có. Worker phải thắng cập nhật có điều kiện khi start/finish; token sai hoặc attempt cũ không được hoàn tất. `dispatch_uncertain` và `execution_uncertain` không được xem là thất bại đã xác nhận. Route retry thủ công dành cho client sở hữu là `POST /v1/jobs/{job_id}/runs/{run_id}/retry`, chỉ nhận run **failed** mới nhất. Biến cũ `LLM_TEXT_MAX_RETRY_ATTEMPTS` không còn là quota admission inference.

Mặc định CPU mock chạy trong Gateway. Mode `modal-cpu-mock` tùy chọn dùng worker từ xa với claim/start/finish có fencing, `modal_call_id` lưu bền vững và replay idempotent không gọi lại worker. Xem [kiểm chứng CPU từ xa](VALIDATION.vi.md#kiểm-chứng-cpu-từ-xa-tùy-chọn). Worker GPU riêng dùng fenced claim. Heartbeat lease từ xa chưa được triển khai. CLI reconcile chỉ phân loại overdue run là uncertain; purge không xóa uncertain job. CircleCI được cấu hình service PostgreSQL 15 riêng biệt để kiểm tra concurrency nhiều process, nhưng nghiệm thu tại local SQLite không thay thế được thử nghiệm PostgreSQL thật hoặc Modal.
