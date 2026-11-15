# Xoay vòng API token

> 🌐 Language / Ngôn ngữ: [English](TOKEN_ROTATION.md) | **Tiếng Việt**


Gateway hỗ trợ Bearer token của owner và SHA-256 digest của các client tùy chọn. Việc thay token **không đổi client ID, quyền sở hữu job hoặc model checkpoint**. Cấu hình được đọc lúc khởi động: **không có endpoint xoay vòng token từ xa và không tự reload secret**.

Sử dụng script offline `scripts/deployment/rotate_api_tokens.py`. Script **chỉ sửa file `.env` riêng tư được chỉ định**; không kết nối Modal, không thay Secret trên nhà cung cấp, không khởi động lại gateway, không tải checkpoint hoặc chạy GPU. Người quản trị phải tự cập nhật Secret, rollout gateway và nghiệm thu token mới ở đúng môi trường.

## Chuẩn bị

1. Xác định đúng workspace, environment, tài khoản và file cấu hình. Kiểm tra job đang xử lý/không xác định trước khi restart. Sao lưu file cấu hình cũ vào vị trí riêng tư để rollback.
2. Sinh token URL-safe ngẫu nhiên, tối thiểu 24 ký tự (khuyến nghị 32+ byte ngẫu nhiên). Lưu token **mỗi file một dòng** và riêng file token cũ/mới. File phải có quyền `0600` và thuộc người dùng đang chạy script. Không đưa raw token vào tham số lệnh, log, Git hoặc issue.
3. Chuẩn bị `.env` riêng tư có quyền `0600`, mỗi biến cấu hình đích chỉ được khai báo **đúng một lần và không bọc dấu nháy**. Script không thay các dòng khác, từ chối key trùng, file symlink, quyền file lỏng lẻo hoặc token cũ không khớp. Thư mục chứa file phải được kiểm soát truy cập.

Tạo file token mới mà không hiển thị giá trị:

```bash
umask 077
python - <<'PY'
import os
import secrets
from pathlib import Path
path = Path('/secure/new-llm-text-token.txt')  # thay đường dẫn riêng tư
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w', encoding='ascii') as out:
    out.write(secrets.token_urlsafe(48) + '\n')
print('Đã tạo file token riêng tư, không in giá trị token.')
PY
```

Các lệnh dưới đây dùng ba đường dẫn **riêng tư**, do bạn tự cấu hình:

```bash
export PRIVATE_ENV=/secure/llm-text.env
export OLD_TOKEN_FILE=/secure/current-llm-text-token.txt
export NEW_TOKEN_FILE=/secure/new-llm-text-token.txt
```

## Thay token của owner

File `.env` cần có `LLM_TEXT_API_BEARER_TOKEN=<token owner hiện tại>` và file token cũ phải khớp chính xác.

```bash
# Dry-run trước, không sửa file:
python scripts/deployment/rotate_api_tokens.py \
  --mode owner --step replace \
  --env-file "$PRIVATE_ENV" --old-token-file "$OLD_TOKEN_FILE" \
  --new-token-file "$NEW_TOKEN_FILE"

# Chỉ thực thi sau khi đã kiểm tra và sao lưu:
python scripts/deployment/rotate_api_tokens.py \
  --mode owner --step replace \
  --env-file "$PRIVATE_ENV" --old-token-file "$OLD_TOKEN_FILE" \
  --new-token-file "$NEW_TOKEN_FILE" --apply
```

Tiếp theo, cập nhật biến đã thay vào **Secret của đúng deployment** bằng quy trình đã phê duyệt; restart/roll over CPU gateway và nghiệm thu bằng một **GET cần Bearer** với token mới. Cập nhật credential ở **server Rails** và notebook riêng tư. Owner token cũ và mới không cùng hoạt động trong một gateway; có thể xảy ra gián đoạn hoặc HTTP 401 trong lúc chuyển đổi, không có cam kết zero-downtime.

## Thay token của từng client với khoảng chuyển tiếp

File `.env` phải chứa JSON không bọc dấu nháy, ví dụ `LLM_TEXT_CLIENT_KEY_HASHES_JSON={"rails_client":["<sha256 của token cũ>"]}`. File token cũ chứa **token gốc**, không phải SHA-256 digest. Dùng cùng một `client-id` ở cả hai bước để job cũ vẫn thuộc đúng client đó.

1. **Stage:** thêm digest mới bên cạnh digest cũ, chưa bỏ digest cũ:

   ```bash
   python scripts/deployment/rotate_api_tokens.py --mode client --step stage \
     --client-id rails_client --env-file "$PRIVATE_ENV" \
     --old-token-file "$OLD_TOKEN_FILE" --new-token-file "$NEW_TOKEN_FILE"
   # Sau khi duyệt dry-run, chạy lại cùng lệnh với --apply.
   ```

2. Cập nhật Secret, restart/reload CPU gateway; thử **cả hai** token ở endpoint GET riêng tư. Chuyển credential phía **server Rails** sang token mới. Kiểm tra job đã tạo vẫn truy xuất được qua `job_id` hoặc `request_id`.
3. **Finalize:** chỉ loại bỏ digest cũ:

   ```bash
   python scripts/deployment/rotate_api_tokens.py --mode client --step finalize \
     --client-id rails_client --env-file "$PRIVATE_ENV" \
     --old-token-file "$OLD_TOKEN_FILE" --new-token-file "$NEW_TOKEN_FILE"
   # Sau khi duyệt dry-run, chạy lại cùng lệnh với --apply.
   ```

4. Cập nhật Secret và restart/reload lần nữa. Xác minh token mới hoạt động còn token cũ bị từ chối. Không thử token sai nhiều lần liên tục: **ba lần thất bại có thể khóa peer 15 phút**. Hủy file token cũ theo chính sách quản lý bí mật.

## An toàn và rollback

- Mặc định **dry-run**, không sửa bất kỳ file nào. `--apply` thay file `.env` local bằng thao tác atomic với quyền `0600` và từ chối ghi đè nếu file thay đổi giữa chừng. Đây **không phải** lệnh sửa Secret trên cloud.
- Nếu rollout lỗi, phục hồi cấu hình riêng tư đã sao lưu bằng quy trình nhà cung cấp rồi restart/reload gateway. Không thay quyền sở hữu job và không retry mù quáng các job không xác định trạng thái.
- **Không** dùng `modal secret create --force`, xóa/tạo lại Secret hay bật GPU chỉ vì muốn thay token. Chưa được kết luận Secret cloud đã đổi cho đến khi đã cập nhật và nghiệm thu thực tế.
- Gateway từ chối SHA-256 digest trùng nhau giữa các client hoặc trùng với owner để tránh lẫn quyền.
- Trong rolling restart nhiều replica, các gateway có thể dùng các bộ secret khác nhau tạm thời. Script không tự thực hiện quy trình zero-downtime.

**Kiểm tra token trùng trên toàn bộ hệ thống:** helper hiện kiểm tra tất cả hash của owner và client trước khi ghi. Token mới của client trùng owner/client khác, hoặc owner token mới trùng client bất kỳ, đều bị từ chối; mapping có hash trùng hoặc sai định dạng cũng bị từ chối. Mục đích là tránh tạo file env khiến gateway không khởi động sau restart. Đây không phải API rotate Secret trên Modal hay bằng chứng triển khai thành công.
