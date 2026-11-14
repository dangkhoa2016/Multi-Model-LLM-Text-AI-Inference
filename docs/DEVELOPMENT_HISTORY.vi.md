# Lịch sử phát triển

> 🌐 Language / Ngôn ngữ: [English](DEVELOPMENT_HISTORY.md) | **Tiếng Việt**

## Các cột mốc truy xuất được

- **Nền tảng gateway:** xây dựng FastAPI contract, strict schema, danh mục model ứng viên và CPU mock.
- **Độ tin cậy và phân quyền:** bổ sung xác thực client, job PostgreSQL, admission, idempotency, fencing và công cụ phục hồi.
- **Kiểm thử và CI:** regression tests CPU, PostgreSQL đa process và GitHub Actions Python 3.11/3.12.
- **Tài liệu và cộng đồng:** hướng dẫn API, bảo mật và vận hành song ngữ, notebook so sánh qua GPU API và quy tắc cộng đồng.
- **Triển khai CPU:** nghiệm thu một lượt Modal CPU worker giả lập rồi trở lại mock nội bộ.
- **Triển khai GPU riêng:** ghi nhận các lượt L40S E2E của Qwen, Ornith Q6_K, Nanbeige Q6_K, Muse Q8_0 và hai biến thể Ornith/Nanbeige Q8_0 tùy chọn. Xem [ma trận nghiệm thu](QUALIFICATION_MATRIX.vi.md) để biết thời điểm và phạm vi.

Xem `git log --format=fuller` để tra ngày của commit và [chỉ mục bằng chứng](EVIDENCE_INDEX.vi.md) để đối chiếu revision của CI và nghiệm thu triển khai.

Xem [Kiến trúc](ARCHITECTURE.vi.md) và lịch sử Git.

## Mốc thời gian Git và bằng chứng nghiệm thu

Repository sử dụng **lịch sử Git A-only đã được tái cấu trúc**. Khi hiệu chỉnh tài liệu/phát hành ngày 22/11/2026, author date và committer date của 33 commit cũ được chủ động giữ nguyên. Vì vậy, một commit mang ngày 15/11 vẫn có thể chứa **biên bản GPU E2E ghi nhận ngày 22/11**. Ngày Git phản ánh niên đại commit được bảo tồn, **không có nghĩa bài GPU test ngày 22/11 đã diễn ra trước đó**.

Để đối chiếu nghiệm thu, dùng ngày được ghi trực tiếp trong biên bản GPU, revision model artifact và GitHub Release notes. Kết quả CI chỉ xác nhận **đúng SHA đã được chạy**, không áp dụng tự động cho SHA khác sau rewrite. Kiểm tra HEAD hiện tại qua [GitHub Actions](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml), [chỉ mục bằng chứng](EVIDENCE_INDEX.vi.md) và [release notes v1.0.0](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0).

## Kiểm tra checkout lịch sử

Publication tests mặc định **nghiêm ngặt** và phải fail nếu thiếu tài liệu EN/VI hoặc file GitHub bắt buộc. Khi chủ động kiểm tra một commit A-only cũ, trước giai đoạn thêm tài liệu, reviewer có thể chạy `LLM_TEXT_HISTORICAL_DOCS_MODE=1 python -m pytest -q tests/test_publication_readiness.py`. Đây **chỉ** là chế độ xem lại lịch sử, không phải nghiệm thu HEAD hiện tại. Các snapshot trước README cuối vẫn có thể fail `scripts/check_structure.py`. Source cuối luôn được kiểm thử mà không bật opt-in.
