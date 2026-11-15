# Triển khai — Tiếng Việt

[English](DEPLOYMENT.md)

## CPU offline (an toàn)

Python 3.11+; không cần GPU hay tài khoản Modal.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
export LLM_TEXT_MODE=mock
export LLM_TEXT_DATABASE_URL='sqlite:///./llm_text_local.sqlite3'
export LLM_TEXT_OWNER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
llm-text-gateway
# Terminal khác: curl http://127.0.0.1:8000/health
```

Không commit/token, không chụp transcript có token, không expose ra Internet. SQLite chỉ dùng một process. PostgreSQL 15+ cần cài `.[postgres]` và chạy Alembic với URL writer riêng tư như hướng dẫn bên dưới; cần sao lưu trước khi migration. Gateway từ chối schema có phiên bản không khớp.

## Modal CPU — chưa nghiệm thu

`modal_app.py` khai báo CPU gateway và CPU mock worker tùy chọn, không có GPU/Volume model. Đây là code chuẩn bị để review, **không** phải cam kết deploy hoạt động. Trước khi chạy lệnh cần xác minh đúng workspace/profile/environment, Secrets, PostgreSQL, Modal SDK, quota và bảo mật. Không tự chạy `modal deploy` khi chưa được cho phép. Mặc định `LLM_TEXT_MODE=mock` thực thi giả lập trên CPU local. Đã có mode `modal-cpu-mock` để gọi CPU worker từ xa **chỉ khi người quản trị chủ động bật**; chưa nghiệm thu Modal thực tế. `modal-gpu` không được hỗ trợ.

## GPU — chưa triển khai

Không có hàm GPU. Không tải checkpoints, stage model, thiết lập lịch schedule. Thử nghiệm Qwen L40S 48 GB + **hard 96 GiB RAM** cần phê duyệt và benchmark riêng. Cần GPU quota, rollback, isolation, và nghiệm thu HTTP end-to-end trước dùng thực tế.

## Cấu hình bảo mật gateway

Các biến giới hạn request CPU-local trước auth là `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PEER` (mặc định `120`) và `LLM_TEXT_MAX_REQUESTS_PER_MINUTE_PER_PROCESS` (mặc định `2000`). Audit ẩn dữ liệu nhạy cảm có thể bật bằng `LLM_TEXT_ACCESS_AUDIT_ENABLED=1` kèm `LLM_TEXT_MAX_AUDIT_EVENTS_PER_MINUTE` (mặc định `120`); cần cấu hình nơi thu thập INFO logs riêng. Xem [.env.example](../.env.example), [Bảo mật](SECURITY.vi.md) và [Xoay vòng token](TOKEN_ROTATION.vi.md). Các giới hạn trong một process chưa đủ khi triển khai nhiều gateway replica công khai mà thiếu edge/Redis limiters.

Script xoay vòng token chỉ sửa `.env` local riêng tư, **không tự đồng bộ provider Secrets** hoặc tự nạp biến vào gateway. Người quản trị phải dùng đúng cơ chế Secret/deployment để áp dụng.

## Cấp Modal Secrets cho CPU Gateway (tự chọn thực hiện)

`modal_app.py` gắn hai Secret riêng, **đã tồn tại**: `multi-model-llm-text-auth` cho `LLM_TEXT_OWNER_TOKEN`, danh sách hash client tùy chọn và `LLM_TEXT_MODE=mock`; `multi-model-llm-text-postgresql` chỉ chứa `LLM_TEXT_DATABASE_URL`. Gateway không nhận token Hugging Face, credential migration hoặc biến GPU. Chưa có nghiệm thu deploy Modal trong gói mã nguồn này.

Trước khi deploy, sao lưu database và chạy Alembic từ URL writer riêng tư, không đưa URL writer vào Gateway Secret:

```bash
export LLM_TEXT_MIGRATION_DATABASE_URL='postgresql+psycopg://USER:PRIVATE_PASSWORD@HOST:5432/DATABASE'
PYTHONPATH=src python -m alembic -c db/alembic.ini upgrade head
PYTHONPATH=src python -m alembic -c db/alembic.ini current --check-heads
```

Tạo file riêng quyền `0600` chứa `LLM_TEXT_OWNER_TOKEN`, `LLM_TEXT_DATABASE_URL`, tùy chọn `LLM_TEXT_CLIENT_KEY_HASHES_JSON` và `LLM_TEXT_MODE=mock`. Chạy dry-run và chỉ áp dụng khi đã xác minh đúng tài khoản, profile và environment Modal:

```bash
PYTHONPATH=src python scripts/deployment/create_modal_secrets.py --env-file /secure/llm-text-gateway.env
PYTHONPATH=src python scripts/deployment/create_modal_secrets.py \
  --env-file /secure/llm-text-gateway.env \
  --profile YOUR_MODAL_PROFILE --environment YOUR_MODAL_ENVIRONMENT --apply
# Chỉ sau khi đã được phê duyệt triển khai:
modal deploy modal_app.py --profile YOUR_MODAL_PROFILE --env YOUR_MODAL_ENVIRONMENT
```

Script không ghi đè Secret cũ, không tự deploy, không gọi GPU; nhưng `--apply` thật sự liên lạc Modal và có thể phát sinh chi phí nhà cung cấp. Kiểm tra sau triển khai bằng **GET-only** và file token chủ sở hữu quyền `0600`:

```bash
PYTHONPATH=src python scripts/deployment/verify_cpu_gateway.py \
  --base-url 'https://YOUR_GATEWAY_HOST' \
  --owner-token-file /secure/current-owner-token.txt
```

Không theo redirect khi mang Bearer token, không dùng HTTP bên ngoài localhost và không xem GET health là bằng chứng model/GPU đã sẵn sàng.


### CPU worker Modal tùy chọn

Ứng dụng cũng khai báo hàm CPU-only `llm_text_cpu_mock_job_worker`: chỉ mount database Secret, **không nhận Bearer owner token**; worker nhận `run_id` và `claim_token`, không tải model. Sau khi gateway CPU đã được nghiệm thu, operator có thể chủ động thay `LLM_TEXT_MODE=modal-cpu-mock` qua quy trình update Secret riêng. **Không bật mode này khi tạo Secret lần đầu**; helper provisioning chỉ chấp nhận `mock`. CPU worker trên Modal vẫn có thể phát sinh chi phí nhà cung cấp. Nếu mất xác nhận spawn, gateway giữ `dispatch_uncertain` và không tự spawn lại; cần kiểm tra thủ công. Không mode nào trong repository có thể chạy GPU.
