# Benchmark và đánh giá hiệu năng — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](BENCHMARK.md) | **Tiếng Việt**


## So sánh GPU qua notebook

[Notebook so sánh GPU](../notebooks/gpu_api_comparison.ipynb) gửi từng job sinh văn bản qua `POST /v1/jobs/generations` tới một gateway GPU riêng đã cấu hình. Dùng cùng đề bài và tham số để đối chiếu câu trả lời. CSV lưu tham số sinh và chỉ số đo, còn revision và phần cứng thực tế cần được xác minh riêng cho mỗi deployment.

Dùng thời gian E2E phía client để so sánh trải nghiệm của cả deployment. Chỉ số này bao gồm chờ hàng đợi, khởi động lạnh, HTTP và polling. Dùng tốc độ đọc và sinh token do engine báo cáo khi có; không chia số token đầu ra của API cho khoảng thời gian engine khác phạm vi. VRAM quan sát là số mẫu tại thời điểm đo. Muốn đánh giá chất lượng hoặc thông lượng dưới tải, cần một quy trình đo riêng.

Notebook mẫu hiện tại thu thập telemetry lifecycle job PostgreSQL và telemetry native của engine khi có. Xem [hợp đồng đo lường API](API_CONTRACT.vi.md#telemetry-inference-tùy-chọn) để biết đơn vị, phạm vi và chỉ số chưa hỗ trợ. Các lượt đo trước có phạm vi đo khác nhau; CSV lịch sử được giữ nguyên.

Notebook hiện tại xuất 43 cột. Các trường khởi động lạnh của provider và VRAM đỉnh chưa đo được không còn trong bảng xuất; vẫn giữ VRAM quan sát và thời gian khởi tạo runtime. Độ phủ tính số giá trị có dữ liệu trên các trường áp dụng được của job đã hoàn thành (8 trường core và 17 trường extended). Decode steps và TTFT/TPOT engine không được Strata hỗ trợ trong hợp đồng hiện tại được loại khỏi mẫu số tương ứng; trường áp dụng được nhưng thiếu số đo vẫn làm giảm độ phủ. CSV để trống giá trị không hỗ trợ. Thay đổi phạm vi độ phủ không phải phép đo mới hay cải thiện hiệu năng.

## Benchmark GPU mới nhất — 36 job (21.700 token)

Lượt so sánh live trên Kaggle ngày 13/12/2026 với NVIDIA L40S hoàn thành **36/36 job** (16 job một lượt và 20 lượt hội thoại trên bốn model), tổng **21.700 token** (5.405 đầu vào và 16.295 đầu ra) trong 20 phút 17 giây. Tất cả là yêu cầu mới, kết thúc tự nhiên và định danh runtime báo cáo khớp. Coverage telemetry trong phạm vi áp dụng: core 270/270, extended 585/585.

Người dùng chạy notebook mẫu từ GitHub trên Kaggle ở chế độ live BOTH, tuần tự, temperature 0, top_p 1.0, tối đa 4096 token đầu ra. Khoảng thời gian 10:49:34–11:09:51 ICT gồm cả validation và preflight ban đầu. Mỗi model hoàn thành chín job; 32/36 job báo cáo tái sử dụng runtime, với một lần load ban đầu cho mỗi model. Không retry, phục hồi GET hay kết quả từ cache. CSV 36 dòng, 43 cột và báo cáo notebook nhất quán về số liệu. Không phân phối artifact thực thi gốc tại đây; các CSV lịch sử bên dưới thuộc những lượt đo khác.

Trung bình cộng trên chín job hoàn thành của mỗi model, ngoại trừ tổng token và startup ban đầu (chỉ job đầu tiên). Tốc độ native Strata và llama.cpp có phạm vi khác nhau; không phải tỷ lệ tổng token chia tổng thời gian. VRAM lấy mẫu không phải đỉnh. Startup runtime không phải khởi động lạnh container provider; thời gian HTTP của SSE persistent gồm tiêu thụ stream và backpressure. CSV có 43 ô trống đúng dự kiến: 16 trường turn của job một lượt, và chín ô cho mỗi trường decode steps, TTFT và TPOT engine chưa được Strata hỗ trợ.

| Model | Input tokens | Output tokens | E2E (s) | Worker (s) | Server total (s) | Queue (s) |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 1450 | 2956 | 50.24 | 21.08 | 46.66 | 23.65 |
| Ornith-1.5-35B-A3B | 1085 | 4732 | 15.76 | 8.96 | 10.64 | 1.64 |
| Nanbeige4.3-33B | 1466 | 3755 | 32.21 | 25.24 | 27.19 | 1.78 |
| Muse-Glimmer-30B | 1404 | 4852 | 35.85 | 27.29 | 30.62 | 3.16 |

| Model | Native reading (TPS) | Native writing (TPS) | Engine TTFT (ms) | Engine TPOT (ms/token) | Sampled VRAM (MiB) | Initial startup (s) | HTTP (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 330.32 | 87.06 | Không hỗ trợ | Không hỗ trợ | 45005 | 150.19 | 4.32 |
| Ornith-1.5-35B-A3B | 683.54 | 134.86 | 107.62 | 7.42 | 40463.22 | 7.40 | 3.99 |
| Nanbeige4.3-33B | 1298.92 | 20.30 | 122.83 | 49.25 | 36244.89 | 5.99 | 20.64 |
| Muse-Glimmer-30B | 341.07 | 23.29 | 175.53 | 42.96 | 29214.56 | 6.24 | 23.11 |

Queue trung bình của Qwen tăng từ 1,761 giây ở lượt trước ngày 13/12 (21.348 token, 16 phút 16 giây) lên 23,645 giây ở lượt này. Chưa xác định nguyên nhân. Đây là quan sát hiệu năng, không phải lỗi sinh văn bản. Thực nghiệm không xác lập chất lượng ngữ nghĩa, chi phí, SLA hoặc hiệu năng trên phần cứng khác. Notebook mẫu lấy từ GitHub tại commit `24d49a85195cd8a0039a8efc334735d341f51aca` (nguồn tại thời điểm thực thi, trước khi tích hợp riêng tài liệu vào lịch sử Git). Đây không phải SHA triển khai đã xác minh của mọi worker.

[Tổng quan và telemetry native](data/fresh-measurement-overview.png) · [Biểu đồ một lượt](data/fresh-single-turn-dashboard.png) · [Biểu đồ hội thoại](data/fresh-multi-turn-dashboard.png) · [Ví dụ lập trình](data/single-turn-recorded-output.png) · [Ví dụ hội thoại](data/continuous-talk-recorded-output.png).

Cả năm ảnh được chụp bằng Chromium từ các phần HTML output đã lưu của notebook thực thi ngày 13/12/2026, có định dạng trình bày và chú thích nguồn. Phần chi tiết request được loại khỏi ảnh; ví dụ lập trình mở một câu trả lời, ví dụ hội thoại dùng thông tin hư cấu. Đây không phải ảnh giao diện Kaggle và không chạy lại inference. Các CSV lịch sử được giữ nguyên; ảnh cũ không thuộc bộ ảnh trình bày phát hành này.

## Benchmark GPU lịch sử — 36 job (21.907 token)

Notebook Kaggle chạy live với bốn model trên NVIDIA L40S, 16 job độc lập và 20 lượt hội thoại, tuần tự, temperature 0, top_p 1.0, tối đa 4096 token đầu ra. Cả 36 job hoàn thành với natural stop và định danh runtime khớp; tất cả là new submission. Tổng 5.405 token đầu vào + 16.502 token đầu ra = 21.907 token.

| Model | Input tokens | Output tokens | Mean E2E (s) | Single-turn E2E (s) | Multi-turn E2E (s) | Mean worker (s) | Mean sampled GPU (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 1450 | 3036 | 34.34 | 58.75 | 14.82 | 21.15 | 45007.00 |
| Ornith-1.5-35B-A3B | 1085 | 4732 | 17.12 | 29.30 | 7.38 | 8.92 | 40464.22 |
| Nanbeige4.3-33B | 1466 | 3755 | 40.39 | 72.18 | 14.95 | 25.81 | 36240.89 |
| Muse-Glimmer-30B | 1404 | 4979 | 40.52 | 70.92 | 16.20 | 27.82 | 29217.56 |

[CSV lần đo lịch sử](data/gpu-comparison-fresh-36jobs.csv).

CSV lịch sử bỏ đúng ba trường định danh/thời điểm tuyệt đối, giữ nguyên mọi giá trị còn lại. E2E và worker không phải thời gian decode; VRAM là mẫu, không phải đỉnh. Startup, HTTP và reuse có ở 27/36 job; không có dữ liệu queue, cold start, prefill, decode, decode TPS hoặc peak VRAM. Không chấm điểm chất lượng. SHA deployment của lượt đo lịch sử này chưa được xác minh; không gán số liệu GPU cho revision phát hành hiện tại.

## Benchmark production — lượt 36 job đã ghi nhận

Lần chạy Kaggle do người dùng thực hiện, `COMPARISON_TYPE="both"`, `RUN_MODE="live"`, tuần tự; temperature 0, top_p 1.0, tối đa 4096 output tokens. NVIDIA L40S; 16 single-turn + 20 continuous-talk jobs; 36/36 completed, natural stop, runtime identity matched; 36 new submissions, không retry/recovery. Thời lượng batch 21 phút 23 giây (đã ghi nhận). Tổng 5.370 input + 17.194 output = 22.564 tokens.

| Model | Input tokens | Output tokens | Mean E2E (s) | Single-turn E2E (s) | Multi-turn E2E (s) | Mean worker (s) | Mean sampled GPU (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 1415 | 3728 | 61.37 | 88.09 | 39.99 | 22.56 | 45005.00 |
| Ornith-1.5-35B-A3B | 1085 | 4732 | 15.15 | 23.98 | 8.09 | 8.97 | 40464.22 |
| Nanbeige4.3-33B | 1466 | 3755 | 30.89 | 60.66 | 7.08 | 25.50 | 36238.89 |
| Muse-Glimmer-30B | 1404 | 4979 | 34.27 | 62.17 | 11.95 | 27.89 | 29215.56 |

Giới hạn: E2E bao gồm dispatch/polling và không phải tốc độ decode. Qwen có mean multi-turn E2E 39,986 s, worker 1,306 s; nguyên nhân chênh lệch chưa được xác định. Startup, inference HTTP và runtime reuse có dữ liệu 27/36; Nanbeige thiếu ba trường này. Queue, cold-start, prefill, decode, decode TPS và peak VRAM không có dữ liệu. Sampled VRAM không phải peak. Không tuyên bố TTFT/TPOT, chất lượng tổng quát, SLA hoặc chi phí. Manual scoring disabled; hội thoại dùng lịch sử do client gửi lại. Dữ liệu 16 job một lượt là lần chạy lịch sử riêng.

**Nguồn gốc phép đo:** Kết quả áp dụng cho revision mô hình, định dạng lượng tử hóa, inference backend và phần cứng đã thử nghiệm. Dữ liệu GPU lịch sử không bao gồm SHA của commit triển khai. Các phép đo này không phải kiểm thử GPU trên revision phát hành hiện tại; kiểm thử tự động của bản phát hành được báo cáo riêng qua CircleCI.

[CSV thực nghiệm](data/gpu-comparison-36jobs.csv). CSV giữ nguyên số liệu đo, đồng thời loại định danh và mốc thời gian tuyệt đối để bảo vệ thông tin riêng tư.

## Kết quả so sánh bốn model

Trong một lượt so sánh Kaggle lịch sử riêng, notebook gửi 16 job một lượt độc lập: lập trình, suy luận, số học và logic trên bốn cấu hình model L40S. Client gửi tuần tự theo model, temperature 0, top_p 1 và max_output_tokens 4096. Cả 16 job hoàn thành với natural stop và định danh runtime báo cáo khớp. Lượt đo sử dụng cấu hình triển khai và notebook trước đó.

[CSV số liệu thực nghiệm](data/gpu-comparison-historical-single-turn.csv) giữ nguyên số liệu Kaggle gốc, đồng thời loại định danh và mốc thời gian tuyệt đối để bảo vệ thông tin riêng tư. Dữ liệu hiện có của lượt đo trước đó gồm CSV và notebook chỉ chứa mã nguồn; không có output đã thực thi hoặc câu trả lời được render. Notebook mẫu hiện tại là revision sau.

| Model | Jobs | Token đầu vào | Token đầu ra | E2E client trung bình (s) | E2E client trung vị (s) | VRAM quan sát trung bình (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3.8-Flash-Next | 4 | 442 | 2761 | 62.96 | 28.34 | 45005.0 |
| Ornith-1.5-35B-A3B | 4 | 274 | 4285 | 35.20 | 21.40 | 40463.5 |
| Nanbeige4.3-33B | 4 | 401 | 3634 | 68.22 | 73.67 | 36237.0 |
| Muse-Glimmer-30B | 4 | 447 | 4141 | 73.31 | 73.28 | 29220.0 |

Tổng: 1.564 token đầu vào + 14.821 token đầu ra = 16.385 token. E2E client, thời gian worker, token, VRAM lấy mẫu và định danh runtime báo cáo có đủ cho 16 job. Startup, inference HTTP và reuse có ở 12/16; các dòng Nanbeige thiếu những trường này. Không có số liệu queue, prefill, decode, token/s decode, server total, cold-start và VRAM đỉnh. Độ dài đầu ra và khởi động lạnh khác nhau, nên bảng chỉ so sánh trải nghiệm E2E quan sát được, không xếp hạng chất lượng model hay tốc độ decode. Không đo điểm chất lượng câu trả lời, chi phí, thông lượng đồng thời hoặc SLA.

Một kiểm tra chức năng production độc lập ngày 11/12 chứng minh cả bốn model có lượt GPU thành công trên tổng năm submission. Budget smoke 512 token khiến Ornith bị cắt và Muse chưa có nội dung hiển thị; một job số học Muse riêng với budget 4096 kết thúc tự nhiên với 780 token đầu ra. Các kiểm tra này không thuộc CSV 16 job và không chứng minh chất lượng câu trả lời. Yêu cầu có nhiều reasoning có thể cần budget đầu ra lớn hơn để sinh câu trả lời hiển thị.

## Persistent runtime và latency

Trong lượt so sánh một lượt lịch sử, Qwen, Ornith và Muse mỗi model báo cáo một runtime lạnh và ba lượt tái sử dụng runtime. Trong lượt 36 job, mỗi model báo cáo một lượt khởi tạo và tám lượt tái sử dụng runtime. Nanbeige không báo cáo reuse, startup hoặc inference HTTP timing trong CSV; thiếu trường không chứng minh không có reuse. Dùng các trường này để phân biệt chi phí khởi động với thời gian inference. Đề bài lặp lại cũng có thể hưởng lợi từ cache; dữ liệu hiện có không tách riêng thông lượng decode.

## Tái hiện kết quả

Bắt đầu với ví dụ một tác vụ ở mục 1 của [notebook mẫu](../notebooks/gpu_api_comparison.ipynb). Kiểm tra số tác vụ ở chế độ xem trước và dùng gateway GPU có xác thực của bạn để suy luận trực tiếp.

Trong CSV, `batch_result_type` cho biết cách thu thập kết quả. Với tệp xuất mới từ notebook mẫu hiện tại, kiểm tra `batch_runtime_identity_check` trước khi so sánh cấu hình. Cả trong CSV đã ghi nhận và tệp xuất mới, kiểm tra `runtime_identity_check` cùng lý do kết thúc ở từng hàng. Tệp từ lần chạy mới còn thiếu thông tin runtime có hậu tố `.runtime-unverified`.

## Endpoint benchmark CPU mock

`POST /v1/jobs/benchmarks` dành cho phép so sánh **ít nhất hai model khác nhau sau khi resolve alias**, yêu cầu `opt_in=true`. Payload cần UUID `request_id`, danh sách `models`, `messages`, `max_gpu_seconds` là số nguyên dương không bị trần bởi ứng dụng. Bản hiện tại **chỉ chạy CPU mock tổng hợp**; `max_gpu_seconds` là tham số chính sách tương lai, chưa có reserve GPU hoặc số liệu sử dụng thật.

### Options riêng theo model

```json
{
  "request_id": "15f42dc0-2754-4ef1-86db-0f6f02d71999",
  "purpose": "comparison",
  "models": ["ornith_1_5_35b_a3b", "nanbeige4_3_33b"],
  "messages": [{"role": "user", "content": "So sánh câu trả lời ứng viên."}],
  "model_config": {"temperature": 0.7, "max_output_tokens": 512},
  "model_configs": {"ornith_1_5_35b_a3b": {"max_output_tokens": 1024}},
  "opt_in": true,
  "max_gpu_seconds": 120
}
```

Metadata từng run lưu cấu hình hiệu lực. Ở mock, các thông số chỉ được **validate và ghi nhận**, chưa tác động lên model thật. Model/option không biết trả 422; catalog không chứng minh GPU compatibility. Lặp lại request ID và payload giữ tính idempotency; không tự retry khi kết quả bất định.

Khi benchmark môi trường GPU của bạn, báo cáo token input/output, timing, cơ sở tính chi phí, cold/warm state, VRAM được lấy mẫu và provenance/revision của model, nêu rõ đơn vị và phương pháp đo. Không bịa số đo, không xếp hạng model dựa trên output giả lập, không xem health endpoint là benchmark.
