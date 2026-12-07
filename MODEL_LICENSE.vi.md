# Giấy phép model và ghi công upstream

> 🌐 Language / Ngôn ngữ: [English](MODEL_LICENSE.md) | **Tiếng Việt**

## Quyền đối với mã nguồn và model

[Giấy phép MIT](LICENSE), copyright © 2026 Đăng Khoa <i.am@dangkhoa.dev>, áp dụng cho mã nguồn gốc và tài liệu do dự án biên soạn. Trọng số model, bản lượng tử hóa GGUF, tokenizer và runtime inference native là artifact của bên thứ ba; repository không phân phối weights hoặc binary. Đây là dự án kỹ thuật độc lập, không phải bản phát hành chính thức của nhà phát hành model.

## Khai báo giấy phép tại revision ghim

| Model / artifact | Giấy phép khai báo tại revision triển khai | Nguồn có thẩm quyền |
|---|---|---|
| [Qwen3.8-Flash-Next GGUF](https://huggingface.co/unsloth/Qwen3.8-Flash-Next-GGUF/tree/f5d175de2cf7f720d45d6064019a81fcf056e986) | `other`; model gốc Qwen Community License 1.0 | [Model gốc Qwen](https://huggingface.co/Qwen/Qwen3.8-Flash-Next/tree/812d96e10a0dd82b69d749e68693698cf6c36daa), [LICENSE gốc](models/licenses/qwen-base-LICENSE.txt) |
| [Ornith-1.5-35B-A3B GGUF](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF/tree/12393612fd4f730ff5aadc23e9b8f9648aa49ceb) | MIT | [Model gốc Ornith](https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B/tree/10fbf86fed7ecee4a061f8b499a618f46001cac1); khai báo model card, chưa thấy LICENSE riêng |
| [Nanbeige4.3-33B GGUF](https://huggingface.co/CVLTAI/Nanbeige4.3-33B-GGUF/tree/27beacab2a230715a74d1817eb6c1c8e785c06a9) | Apache-2.0 | [Model gốc Nanbeige](https://huggingface.co/Nanbeige/Nanbeige4.3-33B/tree/df919e1e2cf077a22204c78b6c826bf3db18bc08), [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| [Muse-Glimmer-30B GGUF](https://huggingface.co/ggml-org/Muse-Glimmer-30B-GGUF/tree/f7904564af4d624372d459825c1eaf23af73677c) | Apache-2.0 | [Model gốc Meta](https://huggingface.co/meta-models/Muse-Glimmer-30B/tree/1297fd7dfeac4598948a5d15886968435c81c2b7), [LICENSE gốc](models/licenses/muse-base-LICENSE.txt) |

[Hồ sơ provenance dạng máy đọc](models/licenses/provenance.json) ghi URL metadata, revision đã resolve và SHA-256 của văn bản pháp lý đã tải. Snapshot model gốc là nguồn tham chiếu, không phải bằng chứng xác định chính xác snapshot gốc dùng để lượng tử hóa.

## Nghĩa vụ của người vận hành

- Giữ thông báo giấy phép và ghi công áp dụng khi phân phối lại; tuân thủ các nghĩa vụ về notice và thay đổi của Apache-2.0 khi có liên quan.
- Qwen Community License 1.0 có điều kiện hiển thị tên model khi vượt ngưỡng thương mại quy định và yêu cầu giấy phép riêng đối với hoạt động thương mại model-as-a-service hoặc trợ lý công việc AI thuộc phạm vi điều khoản. Đọc nguyên văn trước khi cấp quyền cho bên thứ ba hoặc sử dụng thương mại.
- Khai báo trong model card không thay thế toàn bộ văn bản giấy phép, notice hoặc việc thẩm định nguồn gốc bản phái sinh. Chưa thấy file LICENSE riêng trong các repository GGUF đã ghim; không mặc định có quyền phân phối lại không giới hạn.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) và [Strata](https://github.com/Niko1221/Strata) khai báo MIT trong các tệp giấy phép upstream; giấy phép của chúng độc lập với dự án này. Rà soát revision/digest runtime tương ứng trước khi phân phối lại.

Xem ghi chú giấy phép mã nguồn, danh mục giấy phép model và [thông báo bên thứ ba](models/THIRD_PARTY_NOTICES.vi.md). Văn bản upstream tiếng Anh là nguồn có thẩm quyền; hướng dẫn tiếng Việt chỉ giải thích, không thay thế văn bản pháp lý.


ID model: qwen3p8_flash_next, ornith_1_5_35b_a3b, nanbeige4_3_33b, muse_glimmer_30b.

## Trước khi triển khai instance mới hoặc phân phối lại

1. Xác nhận repository upstream, model gốc, người quantize, điều kiện truy cập và giấy phép tại **revision bất biến**.
2. Ghi SHA-256 artifact, engine commit/image digest, phiên bản tokenizer/chat template, cách sử dụng được phép và nghĩa vụ ghi công.
3. Giữ LICENSE/NOTICE/copyright của upstream khi việc phân phối và điều khoản yêu cầu; một liên kết không đồng nghĩa quyền phân phối.
4. Xem xét điều kiện thương mại và derivative, đặc biệt với Qwen Community License 1.0.
5. Với mỗi instance mới, kiểm tra chức năng GPU, hiệu năng và an toàn trong chính môi trường đó sau khi được phê duyệt. Kết quả E2E trong bảng ghi nhận các lượt chạy trong môi trường triển khai riêng của dự án.

Xem [thông báo bên thứ ba](models/THIRD_PARTY_NOTICES.vi.md) và các liên kết giấy phép upstream ở trên.

## Đối chiếu nguồn giấy phép

Metadata của bốn revision GGUF đã được kiểm tra trực tiếp qua API Hugging Face. Ornith khai báo MIT, Nanbeige và Muse khai báo Apache-2.0; Qwen tại revision ghim khai báo `other`. File LICENSE của model Qwen gốc xác nhận Qwen Community License 1.0. Metadata của model gốc được đối chiếu tại revision riêng, không phải chứng cứ về revision base chính xác đã dùng khi lượng tử hóa.

Xem [metadata theo revision](models/licenses/provenance.json), [Qwen LICENSE](models/licenses/qwen-base-LICENSE.txt) và [Muse LICENSE](models/licenses/muse-base-LICENSE.txt). Các văn bản upstream được giữ nguyên byte; không tự tạo copyright notice cho Ornith hoặc Nanbeige khi không có file LICENSE riêng ở nguồn đã kiểm tra.
