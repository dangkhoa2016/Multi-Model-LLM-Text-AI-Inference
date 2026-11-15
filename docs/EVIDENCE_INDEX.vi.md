# Chỉ mục bằng chứng

> 🌐 Language / Ngôn ngữ: [English](EVIDENCE_INDEX.md) | **Tiếng Việt**

## Revision mã nguồn

| Mốc | Revision | Phạm vi |
|---|---|---|
| Checkout đang đọc | `git rev-parse HEAD` | Mã nguồn và tài liệu trong checkout hiện tại |
| Tag object `v1.0.0` trong máy hiện tại | `git rev-parse refs/tags/v1.0.0` | Đối chiếu ref remote trước khi xác nhận phiên bản phát hành |
| Commit đích của `v1.0.0` | `git rev-parse 'v1.0.0^{commit}'` | Snapshot mã nguồn được gắn phiên bản |

Badge phiên bản là giá trị tĩnh; CI kiểm tra giá trị hiển thị khớp `VERSION` và `pyproject.toml` (badge không tự lấy giá trị phiên bản một cách động). Để đối chiếu tag GitHub với tag trong checkout, dùng `git ls-remote origin refs/tags/v1.0.0 'refs/tags/v1.0.0^{}'` và `git rev-parse v1.0.0 'v1.0.0^{commit}'`. Tag cục bộ có thể giữ snapshot đã lấy trước đó.

## Các run CI đã ghi nhận

### Xác minh checkout hiện tại (không nhầm với run lịch sử)

Đối chiếu `git rev-parse HEAD` với SHA thực sự đã kiểm tra trong [lịch sử CI](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml). Nếu đã xác thực GitHub CLI, chạy từ thư mục gốc repository:

```bash
gh run list --repo dangkhoa2016/Multi-Model-LLM-Text-AI-Inference --workflow ci.yml \
  --commit "$(git rev-parse HEAD)" --limit 10 --json databaseId,headSha,status,conclusion
```

Xác nhận `headSha` trùng HEAD hiện tại và cả ba job hoàn thành SUCCESS. Bảng dưới đây liệt kê bằng chứng CI lịch sử theo đúng SHA từng hàng, không nghiệm thu tự động commit đã amend.

| Run | SHA đã kiểm tra | Kết quả |
|---|---|---|
| [CI main 45040005373](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45040005373) | `79cc786ee63494413246c8415ff7e8b99552a8b4` | **3/3 PASS**; Python 3.11/3.12 với PostgreSQL và clean quickstart; chỉ chứng nhận SHA trước đó |
| [CI tag 45040005389](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45040005389) | `79cc786ee63494413246c8415ff7e8b99552a8b4` | **3/3 PASS**; workflow từ tag chỉ chứng nhận SHA lịch sử tương ứng |
| [CI main R6 45019846152](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45019846152) | `3e91f29426f06f055866126c347991e2fc91c5b7` | **3/3 PASS**; Python 3.11/3.12, PostgreSQL, clean quickstart; lịch sử R6, không chứng nhận R7 |
| [CI tag R6 45019845424](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45019845424) | `3e91f29426f06f055866126c347991e2fc91c5b7` | **3/3 PASS**; tag-triggered R6, lịch sử đúng SHA |
| [CI main 45012597263](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45012597263) | `39a8b69ec0f48c12465ee0297fd2e16d960400a3` | **3/3 PASS**; Python 3.11/3.12 với PostgreSQL và clean quickstart, SHA công bố trước lần review này |
| [CI tag 45012596724](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45012596724) | `39a8b69ec0f48c12465ee0297fd2e16d960400a3` | **3/3 PASS**; workflow từ tag xác minh đúng SHA của bản trước |
| [CI main 45011126001](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45011126001) | `5bc18a95cc210555697a96dd1e4165829421d0ed` | **3/3 PASS**; Python 3.11/3.12 + PostgreSQL và clean quickstart, source trước review này |
| [CI tag 45011125941](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45011125941) | `5bc18a95cc210555697a96dd1e4165829421d0ed` | **3/3 PASS**; workflow kích hoạt từ tag, cùng SHA được kiểm tra |
| [CI run 45006238060](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45006238060) | `3e3dec9d97474151798a95e4175c665269c0d8df` | **3/3 PASS**; Python 3.11/3.12 với PostgreSQL và clean quickstart, SHA đã phát hành trước đợt cập nhật tài liệu này |
| [CI run 45003261232](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/45003261232) | `80b5d0eeb4a53238c6b20d6f059b927dae05658d` | **3/3 PASS**; Python 3.11/3.12 với PostgreSQL và clean quickstart, trước đợt rewrite review tiếp theo |
| [CI run 44997173509](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44997173509) | `fa85a3f4ced07afc0151682e88349fb4be695972` | **3/3 PASS**, source công bố gốc ngày 22/11 trước khi hiệu chỉnh tài liệu |
| [CI run 44917181147](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44917181147) | `9ff26d1d972804ab32f5ffa77b6425d83d684764` | 3/3 job đạt với Python 3.11/3.12, PostgreSQL 15 và quickstart SQLite |
| [CI run #59](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44910389533) | `b077542f8fac872dd950b251fd9cfa1333befb43` | 3/3 job đạt với Python 3.11/3.12, PostgreSQL 15 và quickstart SQLite |
| [CI run #58](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44908030403) | `9490bd190dfc2cb37e26bd2f38b9539bd928f96d` | 3/3 job đạt với Python 3.11/3.12, PostgreSQL 15 và quickstart SQLite |
| [CI run lịch sử 44286649297](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/runs/44286649297) | `220881f745b4d9c4ad417948845ee592e15e3128` | 3/3 job đạt, gồm Python 3.11/3.12 với PostgreSQL 15 và quickstart riêng |

[GitHub Release v1.0.0](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0) và [GitHub Actions](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml) cung cấp HEAD phát hành hiện tại cùng **CI run khớp SHA**. Những CI lịch sử trong bảng chỉ nghiệm thu đúng SHA được ghi, không tự áp dụng cho commit đã rewrite.

## Kiểm tra từ checkout

- [Notebook GPU API](../notebooks/gpu_api_comparison.ipynb) so sánh kết quả suy luận thật qua các gateway GPU riêng đã cấu hình.
- [Tiêu chí nghiệm thu](ACCEPTANCE.vi.md) và [test PostgreSQL](../tests/test_postgresql_live.py) mô tả hợp đồng có thể tái kiểm tra.

## Biên bản triển khai

- [Biên bản triển khai CPU](CPU_DEPLOYMENT_RECEIPT.vi.md) ghi nhận một lượt gọi worker CPU mock từ xa và việc chuyển gateway về `mock`.
- [Ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) ghi kết quả L40S theo model đến ngày 22/11/2026, kèm revision artifact và tài liệu triển khai tương ứng. Log gốc và thông tin triển khai chi tiết thuộc hồ sơ triển khai riêng.
