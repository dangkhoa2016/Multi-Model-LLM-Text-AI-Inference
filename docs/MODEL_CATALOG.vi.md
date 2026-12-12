# Danh mục model — Tiếng Việt

> 🌐 Language / Ngôn ngữ: [English](MODEL_CATALOG.md) | **Tiếng Việt**


| Model ID | Nguồn trọng số | Quantization | Runtime | Phạm vi xác nhận |
|---|---|---|---|---|
| `qwen3p8_flash_next` | `unsloth/Qwen3.8-Flash-Next-GGUF` | `UD-IQ4_XS` | Strata v3.1 chọn `UD-IQ4_XS-v31`; L40S, RAM host 96 GiB | GPU L40S E2E PASS |
| `ornith_1_5_35b_a3b` | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `Q8_0` | llama.cpp; L40S | GPU L40S E2E PASS |
| `nanbeige4_3_33b` | `CVLTAI/Nanbeige4.3-33B-GGUF` | `Q8_0` | llama.cpp; L40S | GPU L40S E2E PASS |
| `muse_glimmer_30b` | [ggml-org/Muse-Glimmer-30B-GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF) | `Q8_0` | llama.cpp; L40S | GPU L40S E2E PASS |

Danh mục mode `modal` dùng bốn ID chính; mode mock mặc định có ba ID. Metadata `gpu_ready=false` không phải phép đo readiness. Alias finance_assistant, query_planner và report_analyst là ví dụ, không phải xếp hạng chất lượng. Xem cấu hình Q8, [phạm vi kiểm chứng](VALIDATION.vi.md) và [benchmark](BENCHMARK.vi.md) để đối chiếu revision và phạm vi từng phép đo.

## Trọng số và runtime cố định

Qwen sử dụng bốn shard GGUF (tổng 93.672.359.738 byte), selector `UD-IQ4_XS-v31`, image Strata `ghcr.io/niko1221/strata@sha256:395a27a39c59bd3310a2caf659f83f550947be826c18f2d031b1606bbad3d489`. SHA-256 từng shard được xác minh lúc tải trọng số; worker kiểm tra manifest đã lưu và kích thước file. Xem [cấu hình Modal](../modal_gpu_qwen.py) và [manifest/runtime contract](../src/multi_model_llm_text_ai_inference/engines/strata_qwen.py). Không đóng gói trọng số trong repository.

Đường dẫn trong worker: `/weights/f5d175de2cf7f720d45d6064019a81fcf056e986/UD-IQ4_XS/`.

| GGUF shard | Kích thước (byte) |
|---|---:|
| `Qwen3.8-Flash-Next-UD-IQ4_XS-00001-of-00004.gguf` | 10,946,618 |
| `Qwen3.8-Flash-Next-UD-IQ4_XS-00002-of-00004.gguf` | 49,604,491,008 |
| `Qwen3.8-Flash-Next-UD-IQ4_XS-00003-of-00004.gguf` | 15,256,783,680 |
| `Qwen3.8-Flash-Next-UD-IQ4_XS-00004-of-00004.gguf` | 28,800,138,432 |

Xem [phương pháp benchmark](BENCHMARK.vi.md) để hiểu phạm vi đo. Nghiệm thu runtime không chứng nhận chất lượng tổng quát, thông lượng dưới tải hoặc chi phí.

| Model ID | Revision trọng số |
|---|---|
| `ornith_1_5_35b_a3b` | `12393612fd4f730ff5aadc23e9b8f9648aa49ceb` |
| `qwen3p8_flash_next` | `f5d175de2cf7f720d45d6064019a81fcf056e986` |
| `nanbeige4_3_33b` | `27beacab2a230715a74d1817eb6c1c8e785c06a9` |
| `muse_glimmer_30b` | `f7904564af4d624372d459825c1eaf23af73677c` |

## Trọng số Q8_0: Ornith và Nanbeige

| Thuộc tính | Ornith Q8 | Nanbeige Q8 |
| --- | --- | --- |
| Model ID | `ornith_1_5_35b_a3b` | `nanbeige4_3_33b` |
| GPU mode riêng | `modal-gpu-ornith-q8` | `modal-gpu-nanbeige-q8` |
| Repository | `ornith-ai/Ornith-1.5-35B-A3B-GGUF` | `CVLTAI/Nanbeige4.3-33B-GGUF` |
| Revision | `12393612fd4f730ff5aadc23e9b8f9648aa49ceb` | `27beacab2a230715a74d1817eb6c1c8e785c06a9` |
| Tên tệp | `Ornith-1.5-35B-Q8_0.gguf` | `Nanbeige4.3-33B-q8_0.gguf` |
| Kích thước (byte) | 37802149280 | 35195128544 |
| SHA-256 | `de46c4baf4b4dd85ea438bb0f757f21c38841a353506579979bba114311658c3` | `1f1961698180c0ff68d89d1ba057204538af5f6f4a0ac937c4ea5ec77a4f8472` |
| Giấy phép | MIT | Apache-2.0 |
| Thư mục Q8 riêng | `/weights/ornith-q8` | `/weights/nanbeige-q8` |


## Trọng số Q8_0: Muse

| Thuộc tính | Giá trị cố định |
| --- | --- |
| Model ID | `muse_glimmer_30b` |
| Quantization | `Q8_0` |
| Repository | `ggml-org/Muse-Glimmer-30B-GGUF` |
| Revision | `f7904564af4d624372d459825c1eaf23af73677c` |
| Tệp | `Muse-Glimmer-30B-Q8_0.gguf` |
| Kích thước byte | `29612961088` |
| SHA-256 | `2c280b3334b8d980412cf26e1ef62b65cea293e99cce1a8d8b934aa17c2c0bce` |
| License | `apache-2.0` |
| GPU | Một L40S 48 GB |
| Runtime | CUDA llama.cpp image được pin digest trong `modal_gpu_muse.py` |

Muse cần llama-server b10353 hoặc mới hơn có hỗ trợ kiến trúc Muse; dùng image CUDA đã pin trong `modal_gpu_muse.py`.

## CPU preflight Nanbeige

Kiểm tra chỉ đọc profile Q8_0 chuẩn, không chạy GPU hoặc tải trọng số.

### Cách chạy

Chỉ kiểm tra profile offline, không gọi mạng:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py
```

Kiểm tra thêm metadata và tokenizer JSON online (không tải weights):

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --online-metadata --online-template
```

Xem trước lệnh llama-server localhost — **không thực thi** và không cần tải GGUF:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --weights-path /weights/nanbeige-q8/Nanbeige4.3-33B-q8_0.gguf \
  --preview-command --ctx-size 2048 --gpu-layers 99
```

Chỉ sau khi đã có file thật, tự kiểm tra toàn bộ kích thước và SHA-256:

```bash
PYTHONPATH=src python -B scripts/operations/nanbeige_cpu_preflight.py \
  --weights-path /weights/nanbeige-q8/Nanbeige4.3-33B-q8_0.gguf \
  --verify-weights
```

Tham số `--verify-weights` chỉ đọc file sẵn có; không tải file. `--preview-command` chỉ xuất mảng argv, không chạy process.
