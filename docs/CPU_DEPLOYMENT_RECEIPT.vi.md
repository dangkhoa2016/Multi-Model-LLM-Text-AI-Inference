# Biên bản nghiệm thu CPU mock từ xa — bản tổng hợp đã ẩn dữ liệu

> 🌐 Language / Ngôn ngữ: [English](CPU_DEPLOYMENT_RECEIPT.md) | **Tiếng Việt**

**Ngày ghi nhận:** 18/11/2026. **Phạm vi source:** gateway phiên bản 1.0.0, trước lượt cập nhật tài liệu này. **SHA của bản deployment:** chưa được đối chiếu công khai với commit source hiện tại.

**Hành vi đã nghiệm thu:** một request có kiểm soát đã chạy qua worker Modal **CPU mock giả lập** từ xa; gateway lưu định danh lời gọi provider, đối chiếu kết quả và xác minh hành vi idempotency/replay. Gateway được đưa về chế độ `mock` nội bộ sau thử nghiệm.

**Giới hạn bằng chứng:** đây là biên bản tổng hợp đã ẩn thông tin do chủ dự án xác nhận, không phải log thô công khai. URL riêng, call ID, credential và PostgreSQL dump không được đưa vào đây. Kết quả không chứng minh GPU worker, model weights, inference LLM thật, throughput, chất lượng, chi phí hay production SLA.

Để tự tái lập, xem [Ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md), [Bằng chứng CI](EVIDENCE_INDEX.vi.md) và [Bài kiểm thử CPU API](../tests/test_api.py).
