# Ma trận nghiệm thu

> 🌐 Language / Ngôn ngữ: [English](QUALIFICATION_MATRIX.md) | **Tiếng Việt**

## Nghiệm thu theo tính năng

| Tính năng | Bằng chứng | Kết quả |
|---|---|---|
| FastAPI CPU, xác thực và schema chặt chẽ | Unit/integration test offline | Đã kiểm tra |
| Job PostgreSQL chung, idempotency và fencing | CI Python 3.11/3.12 với PostgreSQL 15 | Đạt tại revision CI tương ứng |
| Inference đã xác thực không có quota do ứng dụng áp đặt | [Chính sách hiện hành](USAGE_POLICY.vi.md) và regression test | Đã kiểm tra |
| CPU mock quickstart an toàn | Lệnh curl trong README và test tự động | Chỉ kết quả giả lập |
| Notebook so sánh GPU | Test fixture offline, CI không chạy GPU | Preview, truy xuất job và metrics đạt |
| Modal CPU mock worker tùy chọn | [Biên bản triển khai CPU](CPU_DEPLOYMENT_RECEIPT.vi.md) | Một lượt mock từ xa hoàn thành |
| Inference GPU L40S riêng tư | Sáu cấu hình ở bảng dưới | GPU E2E PASS (không chứng minh chất lượng/throughput) |
| Chất lượng, throughput tải và chi phí USD thực tế | Cần đánh giá riêng | Chưa nghiệm thu |
| Bảo vệ HTTP phân tán đa gateway và production SLA | Guard trước xác thực theo process | Chưa nghiệm thu |

## Bằng chứng GPU E2E riêng tư đến 22/11/2026

Bằng chứng áp dụng cho **deployment riêng đã thử**, không phải GPU endpoint công khai hoặc cam kết cho instance khác. Bốn model chính và hai biến thể Q8_0 tùy chọn; Ornith/Nanbeige **vẫn mặc định Q6_K**.

| Model / quantization | Kết quả | Revision weights upstream | Chi tiết |
|---|---|---|---|
| Qwen3.8-Flash-Next / UD-IQ4_XS | GPU E2E PASS | `f5d175de2cf7f720d45d6064019a81fcf056e986` | [Danh mục model](MODEL_CATALOG.vi.md) |
| Ornith-1.5-35B-A3B / Q6_K | GPU E2E PASS (ghi nhận 8 run hoàn thành) | `12393612fd4f730ff5aadc23e9b8f9648aa49ceb` | [Biên bản Ornith lịch sử](GPU_ORNITH_P2.vi.md) |
| Nanbeige4.3-33B / Q6_K | GPU E2E PASS | `27beacab2a230715a74d1817eb6c1c8e785c06a9` | [Biên bản Nanbeige](NANBEIGE_PREFLIGHT.vi.md) |
| Muse-Glimmer-30B / Q8_0 | GPU E2E PASS | `f7904564af4d624372d459825c1eaf23af73677c` | [Bằng chứng Muse Q8](MUSE_Q8_PREFLIGHT.vi.md) |
| Ornith-1.5-35B-A3B / Q8_0 (tùy chọn) | GPU E2E PASS | `12393612fd4f730ff5aadc23e9b8f9648aa49ceb` | [Ứng viên Q8](Q8_CANDIDATES.vi.md) |
| Nanbeige4.3-33B / Q8_0 (tùy chọn) | GPU E2E PASS | `27beacab2a230715a74d1817eb6c1c8e785c06a9` | [Ứng viên Q8](Q8_CANDIDATES.vi.md) |

Các revision nhận diện artifact upstream, không tự xác minh weights tại deployment khác. Repository chứa bản tổng hợp nghiệm thu chứ không công khai log riêng tư. Request `mock=false` hoàn thành chứng minh lượt inference đó; VRAM quan sát không phải peak VRAM, worker runtime không phải end-to-end latency. Xem [chỉ mục bằng chứng](EVIDENCE_INDEX.vi.md), [license model](../models/LICENSES.vi.md) và [chính sách inference](USAGE_POLICY.vi.md).
