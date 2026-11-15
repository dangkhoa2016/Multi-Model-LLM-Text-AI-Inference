# Chính sách sử dụng inference và năng lực hệ thống

> 🌐 Language / Ngôn ngữ: [English](USAGE_POLICY.md) | **Tiếng Việt**

## Không áp quota số lượt sử dụng

Request generation đã xác thực **không bị giới hạn số job/phút, job/ngày, model run/ngày, lượt GPU/ngày, job đang chờ hoặc run đang chờ của model** bởi ứng dụng. Polling các job đã xác thực không bị quota tần suất. Bộ theo dõi HTTP in-flight chỉ ghi metrics, không từ chối request vì đã có request khác đang chạy. Trong mã nguồn hiện tại, private GPU worker không bị khóa bởi `max_containers=1`.

Các biến môi trường cũ `LLM_TEXT_MAX_JOBS_PER_MINUTE_PER_CLIENT`, `LLM_TEXT_MAX_JOBS_PER_DAY_PER_CLIENT`, `LLM_TEXT_MAX_MODEL_RUNS_PER_DAY_PER_CLIENT`, `LLM_TEXT_GPU_GLOBAL_DAILY_RESERVATIONS_LIMIT`, `LLM_TEXT_MAX_OUTSTANDING_JOBS_PER_CLIENT`, `LLM_TEXT_MAX_PENDING_RUNS_PER_MODEL`, `LLM_TEXT_MAX_JOB_POLLS_PER_MINUTE_PER_CLIENT`, `LLM_TEXT_MAX_INFLIGHT_REQUESTS` và `LLM_TEXT_MAX_INFLIGHT_REQUESTS_PER_PEER` được giữ để tương thích cấu hình cũ nhưng **không dùng để chặn admission job**. Các bộ đếm lịch sử có thể vẫn tồn tại trong PostgreSQL; không cần reset hoặc migration database. Deployment cũ vẫn chạy snapshot cũ cho tới khi được deploy lại.

## Giữ cơ chế bảo mật và tính đúng đắn

Vẫn bắt buộc xác thực, khóa tạm thời khi thử token sai liên tiếp, bảo vệ endpoint công khai/ẩn danh, cô lập quyền sở hữu job, idempotency, transaction lock trong PostgreSQL, claim fencing và cấm tự phát lại GPU run chưa rõ kết quả. Đây **không phải quota chi tiêu GPU theo ngày**.

Gateway text inference cũng **không áp trần tùy tiện đối với độ dài prompt, số message, output tokens, kích thước body HTTP hoặc độ dài text phản hồi**. Các giới hạn cũ 160 tokens, 2.000 ký tự, context 2.048, HTTP body 128 KiB và response 64 KiB đã bị loại bỏ. llama.cpp dùng context 0 theo metadata model; Strata tự chọn context runtime. Giá trị output tokens do người dùng yêu cầu được chuyển tiếp mà không bị gateway chặn bởi một trần cứng.

**Tài nguyên vẫn hữu hạn.** Context thực của model, VRAM/RAM, timeout vận hành, giới hạn nền tảng và chi phí Modal vẫn có hiệu lực. Schema hợp lệ, xác thực, idempotency và cấm chạy lại tác vụ chưa rõ kết quả vẫn được giữ. Request lớn có thể thất bại vì tài nguyên; không thể suy ra khả năng model vô hạn.

Chi phí GPU thực tế do Modal tính; ứng dụng không có hard cap tiền USD. Người vận hành tự cấu hình và theo dõi ngân sách trên tài khoản Modal.

## Triển khai thay đổi

- Cần deploy lại gateway và worker theo mã nguồn mới: chỉnh file Git không tự thay đổi snapshot Modal đã deploy.
- Kiểm tra run chưa rõ kết quả trước khi gửi mới; không phát lại cùng claim.
- Chạy đầy đủ CPU regression và thử GPU E2E riêng cho model đã chọn trước khi công bố nghiệm thu.
- Không tạo database PostgreSQL, Modal Environment hoặc Volume mới chỉ để thay đổi chính sách.
