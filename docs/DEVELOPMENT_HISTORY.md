# Development history

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](DEVELOPMENT_HISTORY.vi.md)

## Traceable milestones

- **Initial gateway foundation:** establish the FastAPI contract, strict schemas, model candidate catalog and CPU mock.
- **Reliability and isolation:** introduce client authentication, durable jobs, PostgreSQL admission, idempotency, fencing and recovery operations.
- **Testing and CI:** add deterministic CPU regressions and PostgreSQL cross-process tests. GitHub Actions covers Python 3.11/3.12.
- **Documentation and community:** publish bilingual API, security and operations guidance, a GPU API comparison notebook and governance files.
- **CPU deployment validation:** complete one synthetic Modal CPU worker call, then restore the default local mock.
- **Private GPU deployments:** record end-to-end L40S runs for Qwen, Ornith Q6_K, Nanbeige Q6_K and Muse Q8_0, then optional Ornith/Nanbeige Q8_0 variants. See the [qualification matrix](QUALIFICATION_MATRIX.md) for dates and scope.

Use `git log --format=fuller` for source commit dates and the [evidence index](EVIDENCE_INDEX.md) for dates and revisions associated with CI and deployment validation.

See [Architecture](ARCHITECTURE.md) and the Git commit history.

## Publication-history timestamps and test evidence

This repository has a **reconstructed A-only Git history**. During documentation/publication corrections on November 22, 2026, the original author and committer dates of the existing 33 commits were intentionally preserved. A commit dated November 15 may therefore contain a later **dated GPU E2E receipt from November 22**. The Git timestamp describes the preserved commit chronology; it is **not evidence that a later GPU test was performed earlier**.

For acceptance claims, use the date explicitly recorded in the relevant GPU receipt, its model artifact revision and the GitHub Release notes. CI results certify **only their exact tested commit SHA**, not an older or newer rewritten SHA. Verify the current HEAD through the [GitHub Actions workflow](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/actions/workflows/ci.yml), the [evidence index](EVIDENCE_INDEX.md) and the [v1.0.0 release notes](https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0).

## Historical checkout validation

The default publication checks are **strict** and must fail when required EN/VI or GitHub governance files are deleted. When deliberately inspecting an older A-only commit created before the documentation stage, reviewers may run `LLM_TEXT_HISTORICAL_DOCS_MODE=1 python -m pytest -q tests/test_publication_readiness.py`. This is **only** an explicit historical audit, not the published HEAD acceptance path. Earlier snapshots may still fail `scripts/check_structure.py` because they precede the final README-only commit. The final source is always checked without this opt-in.
