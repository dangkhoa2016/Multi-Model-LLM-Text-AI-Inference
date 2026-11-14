"""Offline publication checks for public EN/VI documentation and source metadata."""
from __future__ import annotations

import os
import re
import shutil

import pytest
import tomllib
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from multi_model_llm_text_ai_inference.database import SCHEMA_REVISION

ROOT = Path(__file__).resolve().parents[1]
LOCAL_LINK = re.compile(r"(?<!!)\[[^\]\n]+\]\(([^)]+)\)")


def _allow_incomplete_historical_docs() -> bool:
    """Only an explicit historical checkout audit may skip future documents."""
    return os.environ.get("LLM_TEXT_HISTORICAL_DOCS_MODE") == "1"


def require_final_readmes() -> None:
    """Never infer 'historical checkout' from missing protected files at HEAD."""
    en = (ROOT / "README.md").is_file()
    vi = (ROOT / "README.vi.md").is_file()
    if not en and not vi and _allow_incomplete_historical_docs():
        pytest.skip("Historical checkout precedes the final README-only commit")
    assert en and vi, "The published source must include both README languages"



def test_public_markdown_links_resolve_without_network_calls():
    """Validate links after the staged bilingual docs inventory is complete."""
    require_complete_documentation_milestone()
    missing = []
    for document in ROOT.rglob("*.md"):
        if any(part in {".venv", ".git", ".pytest_cache", ".mypy_cache"} for part in document.parts):
            continue
        for match in LOCAL_LINK.finditer(document.read_text(encoding="utf-8")):
            href = match.group(1).strip()
            href = href.split("#", 1)[0].split("?", 1)[0]
            if not href or href.startswith(("https:", "http:", "mailto:", "/")):
                continue
            target = document.parent / unquote(href)
            if not target.exists():
                missing.append(f"{document.relative_to(ROOT)}: {href}")
    assert not missing, "Missing local Markdown links: " + "; ".join(sorted(missing))


def test_bilingual_documentation_has_matching_public_counterparts():
    for english in (ROOT / "docs").glob("*.md"):
        if english.name.endswith(".vi.md") or english.name == "DECISIONS.md":
            continue
        assert english.with_name(english.stem + ".vi.md").is_file(), english.name
    require_final_readmes()


def test_public_version_and_migration_references_match_source():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert version == package["project"]["version"] == "1.0.0"
    migration = ROOT / "db" / "migrations" / "versions" / (
        SCHEMA_REVISION + "_quota_maintenance.py"
    )
    assert migration.is_file()
    require_final_readmes()
    for language in ("", ".vi"):
        readme = (ROOT / f"README{language}.md").read_text(encoding="utf-8")
        deployment = (ROOT / "docs" / f"DEPLOYMENT{language}.md").read_text(
            encoding="utf-8"
        )
        acceptance = (ROOT / "docs" / f"ACCEPTANCE{language}.md").read_text(
            encoding="utf-8"
        )
        assert version in readme
        assert SCHEMA_REVISION in deployment and SCHEMA_REVISION in acceptance
        # Historic counts become misleading after adding new test cases.
        assert "70 tests" not in readme
        assert "70 bài test" not in readme


def test_six_gpu_variants_render_in_one_contiguous_readme_table():
    """A blank line terminates a CommonMark table; all six model rows must follow the header."""
    require_final_readmes()
    expected = (
        "qwen3p8_flash_next", "ornith_1_5_35b_a3b",
        "nanbeige4_3_33b", "muse_glimmer_30b",
        "ornith_1_5_35b_a3b_q8", "nanbeige4_3_33b_q8",
    )
    for suffix in ("", ".vi"):
        text = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
        header = "| ID | Upstream candidate | Initial quant | Status |" if not suffix else (
            "| Model ID | Nguồn | Quant thử đầu tiên | Trạng thái |"
        )
        lines = text.splitlines()
        starts = [i for i, line in enumerate(lines) if line == header]
        assert len(starts) == 1
        start = starts[0]
        assert lines[start + 1].startswith("|---")
        rows = lines[start + 2:start + 2 + len(expected)]
        assert len(rows) == len(expected)
        for row, model_id in zip(rows, expected):
            assert row.startswith("| " + chr(96) + model_id + chr(96) + " |"), (suffix, model_id, row)
            assert row.count("|") >= 5
        assert lines[start + 2 + len(expected)] == ""


def test_public_readmes_keep_mock_vs_gpu_boundary_explicit():
    require_final_readmes()
    en = (ROOT / "README.md").read_text(encoding="utf-8")
    vi = (ROOT / "README.vi.md").read_text(encoding="utf-8")
    for content in (en, vi):
        assert "CPU" in content and "GPU" in content
        assert "mock" in content
        assert "PostgreSQL" in content
        assert "SQLite" in content


def require_complete_documentation_milestone() -> None:
    """Fail closed in normal CI; allow intentional historical audits to opt in."""
    marker = ROOT / ".github/ISSUE_TEMPLATE/config.yml"
    if not marker.is_file() and _allow_incomplete_historical_docs():
        pytest.skip("Historical checkout predates bilingual community templates")
    assert marker.is_file(), "Required GitHub issue configuration is missing"


def test_every_markdown_document_has_bilingual_switch_and_counterpart():
    """Make future doc additions fail CI unless EN/VI navigation remains usable."""
    require_complete_documentation_milestone()
    for doc in ROOT.rglob("*.md"):
        if any(part in {".git", ".venv", ".pytest_cache", ".mypy_cache"}
               for part in doc.relative_to(ROOT).parts):
            continue
        if doc.name.endswith(".vi.md"):
            peer = doc.with_name(doc.name[:-6] + ".md")
            self_label, other_label = "**Tiếng Việt**", "[English]("
        else:
            peer = doc.with_name(doc.stem + ".vi.md")
            self_label, other_label = "**English**", "[Tiếng Việt]("
        text = doc.read_text(encoding="utf-8")
        assert peer.is_file(), f"Missing translation for {doc.relative_to(ROOT)}"
        assert "> 🌐 Language / Ngôn ngữ:" in text, doc.relative_to(ROOT)
        assert self_label in text and other_label in text, doc.relative_to(ROOT)
        if "ISSUE_TEMPLATE" in doc.parts:
            assert f"template={peer.name}" in text, doc.relative_to(ROOT)
        elif "PULL_REQUEST_TEMPLATE" in doc.parts:
            assert f"template={peer.name}" in text, doc.relative_to(ROOT)
        elif doc.name in {"pull_request_template.md", "pull_request_template.vi.md"}:
            selected = "pull_request.vi.md" if doc.name.endswith(".md") and not doc.name.endswith(".vi.md") else "pull_request.md"
            assert f"template={selected}" in text, doc.relative_to(ROOT)
        else:
            assert f"({peer.name})" in text, doc.relative_to(ROOT)


def test_mit_identity_and_model_license_boundaries():
    require_complete_documentation_milestone()
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Copyright (c) 2026 Đăng Khoa <i.am@dangkhoa.dev>" in license_text
    for lang in ("", ".vi"):
        notes = (ROOT / f"LICENSE-NOTES{lang}.md").read_text(encoding="utf-8")
        model = (ROOT / "models" / f"LICENSES{lang}.md").read_text(
            encoding="utf-8")
        assert "MIT" in notes and "Qwen Community License 1.0" in model
        assert "Apache-2.0" in model
        for key in ("qwen3p8_flash_next", "ornith_1_5_35b_a3b",
                    "nanbeige4_3_33b", "muse_glimmer_30b"):
            assert key in model
    assert "model weight" in (ROOT / "models/LICENSES.md").read_text()


def test_github_governance_and_readme_badges_present():
    require_complete_documentation_milestone()
    require_final_readmes()
    root = ROOT / ".github"
    assert (root / "workflows/ci.yml").is_file()
    assert (root / "dependabot.yml").is_file()
    assert (root / "CODEOWNERS").is_file()
    assert (root / "ISSUE_TEMPLATE/config.yml").is_file()
    for stem in ("bug_report", "feature_request", "documentation", "question"):
        for lang in ("", ".vi"):
            assert (root / "ISSUE_TEMPLATE" / f"{stem}{lang}.md").is_file()
    for lang in ("", ".vi"):
        readme = (ROOT / f"README{lang}.md").read_text(encoding="utf-8")
        assert "version-1.0.0" in readme
        assert "inference-CPU%20mock" in readme
        assert f"docs/README{lang}.md" in readme


def test_missing_required_config_is_an_error_not_a_historical_skip(
    tmp_path, monkeypatch,
):
    """A deleted protected file must not turn off publication checks."""
    monkeypatch.delenv("LLM_TEXT_HISTORICAL_DOCS_MODE", raising=False)
    monkeypatch.setattr(__import__(__name__, fromlist=["ROOT"]), "ROOT", tmp_path)
    with pytest.raises(BaseException) as captured:
        require_complete_documentation_milestone()
    assert isinstance(captured.value, AssertionError), (
        "Missing required inventory must fail, not skip"
    )


def test_missing_translation_and_broken_link_are_detected(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_TEXT_HISTORICAL_DOCS_MODE", raising=False)
    monkeypatch.setattr(__import__(__name__, fromlist=["ROOT"]), "ROOT", tmp_path)
    config = tmp_path / ".github/ISSUE_TEMPLATE/config.yml"
    config.parent.mkdir(parents=True)
    config.write_text("blank_issues_enabled: false\n")
    (tmp_path / "SUPPORT.md").write_text(
        "# Support\n> 🌐 Language / Ngôn ngữ: **English** | "
        "[Tiếng Việt](SUPPORT.vi.md)\n\n[Broken](gone.md)\n"
    )
    with pytest.raises(AssertionError, match="Missing translation"):
        test_every_markdown_document_has_bilingual_switch_and_counterpart()
    with pytest.raises(AssertionError, match="Missing local Markdown links"):
        test_public_markdown_links_resolve_without_network_calls()


def _assert_template_creation_link(source: str, path: str, template: str) -> None:
    links = [match.group(1) for match in LOCAL_LINK.finditer(source)
             if "template=" in match.group(1)]
    assert len(links) == 1, "Expected one template-selection link"
    parts = urlsplit(links[0].replace("YOUR_FEATURE_BRANCH", "review-feature"))
    assert parts.scheme == "https" and parts.netloc == "github.com"
    assert parts.path == f"/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/{path}"
    assert parse_qs(parts.query, keep_blank_values=True).get("template") == [template]


def test_github_named_templates_have_real_language_selection_urls():
    """Check GitHub's supported paths and compare/issue creation parameters."""
    require_complete_documentation_milestone()
    base = ROOT / ".github"
    named = base / "PULL_REQUEST_TEMPLATE"
    for suffix in ("", ".vi"):
        peer = ".vi" if not suffix else ""
        canonical = named / f"pull_request{suffix}.md"
        default = base / f"pull_request_template{suffix}.md"
        assert canonical.is_file() and default.read_text() == canonical.read_text()
        text = canonical.read_text()
        _assert_template_creation_link(
            text, "compare/main...review-feature", f"pull_request{peer}.md",
        )
        assert "YOUR_FEATURE_BRANCH" in text
        assert "## CPU" in text or "## Kiểm thử CPU" in text
        assert text.count("- [ ]") == 9
    for name in ("bug_report", "feature_request", "documentation", "question"):
        for suffix in ("", ".vi"):
            peer = ".vi" if not suffix else ""
            source = (base / "ISSUE_TEMPLATE" / f"{name}{suffix}.md").read_text()
            expected = f"{name}{peer}.md"
            _assert_template_creation_link(source, "issues/new", expected)
    assert ".github/ISSUE_TEMPLATE/config.yml" in (
        ROOT / "scripts/check_structure.py").read_text()


@pytest.mark.parametrize("kind, old, new", [
    ("pr", "/compare/main...", "/compare/other-base..."),
    ("pr", "template=pull_request.vi.md", "template=pull_request.vi.md&template=pull_request.md"),
    ("issue", "/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/issues/new?",
     "/another-owner/another-repo/issues/new?"),
    ("issue", "https://github.com/", "https://example.invalid/"),
    ("issue", "template=bug_report.vi.md", "template=bug_report.vi.md&template=bug_report.md"),
])
def test_template_selection_checks_reject_malformed_source_links(
    kind, old, new, tmp_path, monkeypatch,
):
    """The real template href, not a constructed expected URL, is the contract."""
    shutil.copytree(ROOT / ".github", tmp_path / ".github")
    (tmp_path / "scripts").mkdir()
    shutil.copyfile(ROOT / "scripts/check_structure.py", tmp_path / "scripts/check_structure.py")
    if kind == "pr":
        targets = (
            tmp_path / ".github/PULL_REQUEST_TEMPLATE/pull_request.md",
            tmp_path / ".github/pull_request_template.md",
        )
    else:
        targets = (tmp_path / ".github/ISSUE_TEMPLATE/bug_report.md",)
    for target in targets:
        source = target.read_text(encoding="utf-8")
        assert old in source
        target.write_text(source.replace(old, new), encoding="utf-8")
    monkeypatch.delenv("LLM_TEXT_HISTORICAL_DOCS_MODE", raising=False)
    monkeypatch.setattr(__import__(__name__, fromlist=["ROOT"]), "ROOT", tmp_path)
    with pytest.raises(AssertionError):
        test_github_named_templates_have_real_language_selection_urls()


def test_readme_decisions_and_evidence_agree_on_gpu_scope():
    require_final_readmes()
    for suffix in ("", ".vi"):
        decisions = (ROOT / "docs" / f"DECISIONS{suffix}.md").read_text(encoding="utf-8")
        config = (ROOT / "docs" / f"MODEL_CONFIGURATION{suffix}.md").read_text(
            encoding="utf-8"
        )
        evidence = (ROOT / "docs" / f"EVIDENCE_INDEX{suffix}.md").read_text(
            encoding="utf-8"
        )
        readme = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
        assert "Q8_0" in decisions
        assert "L40S" in decisions and "GPU" in decisions
        assert "45006238060" in evidence
        assert "3e3dec9d97474151798a95e4175c665269c0d8df" in evidence
        assert "model_configs" in readme and "model_configs" in config
        assert "No actual LLM has been loaded or benchmarked" not in decisions
        assert "Chưa tải hoặc benchmark LLM thật" not in decisions
        assert "These options have not been tested against actual GPU engines" not in config
        assert "chưa nghiệm thu engine GPU" not in config


def test_current_ci_lookup_and_readme_heading_hierarchy():
    require_final_readmes()
    for suffix, heading in (("", "At a glance"), (".vi", "Tổng quan nhanh")):
        readme = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
        index = (ROOT / "docs" / f"EVIDENCE_INDEX{suffix}.md").read_text(
            encoding="utf-8"
        )
        assert f"## {heading}\n" in readme
        assert f"### {heading}\n" not in readme
        assert "COMPARISON_RUN_ID" in readme
        assert "45011126001" in index and "45011125941" in index
        assert 'gh run list --repo dangkhoa2016/' in index
        assert '$(git rev-parse HEAD)' in index


def test_review_r5_documentation_consistency():
    require_final_readmes()
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    vietnamese = (ROOT / "README.vi.md").read_text(encoding="utf-8")
    assert "ActiveRecord" in english and "BigDecimal" in english
    assert "effective_confirmed" in english and "effective_confirmed" in vietnamese
    for lang in ("", ".vi"):
        evidence = (ROOT / "docs" / f"EVIDENCE_INDEX{lang}.md").read_text(
            encoding="utf-8"
        )
        assert evidence.count("gh run list --repo dangkhoa2016/") == 1
        assert "45012597263" in evidence and "45012596724" in evidence
    notebook = (ROOT / "notebooks/gpu_api_comparison.ipynb").read_text(
        encoding="utf-8"
    )
    assert "APPROVED_UNTIMED_429_REQUEST_IDS" in notebook
    assert "COMPARISON_RUN_ID" in notebook

def test_current_operations_troubleshooting_do_not_advertise_legacy_quotas():
    for lang in ("", ".vi"):
        operations = (ROOT / "docs" / f"OPERATIONS{lang}.md").read_text(encoding="utf-8")
        troubleshooting = (ROOT / "docs" / f"TROUBLESHOOTING{lang}.md").read_text(encoding="utf-8")
        assert "100 jobs/day" not in operations
        assert "jobs/ngày" not in operations
        assert "no application-imposed" in operations.lower() or "không áp quota" in operations
        assert "quota-window" in operations
        assert "L40S" in operations
        assert "HTTP 429 quota" not in troubleshooting
        assert "HTTP 429 vì quota" not in troubleshooting


def test_review_r7_readme_and_policy_alignment():
    for lang in ("", ".vi"):
        readme = (ROOT / f"README{lang}.md").read_text(encoding="utf-8")
        ops = (ROOT / "docs" / f"OPERATIONS{lang}.md").read_text(encoding="utf-8")
        clients = (ROOT / "docs" / f"CLIENT_INTEGRATION{lang}.md").read_text(
            encoding="utf-8"
        )
        evidence = (ROOT / "docs" / f"EVIDENCE_INDEX{lang}.md").read_text(
            encoding="utf-8"
        )
        assert "purpose=general_chat" in readme
        assert "response_format.type=text" in readme
        assert "HTTP 422" in readme
        assert "GET /v1/models" in readme and "Bearer" in readme
        assert "45019846152" in evidence and "45019845424" in evidence
        assert "3e91f29426f06f055866126c347991e2fc91c5b7" in evidence
        assert ("public/anonymous routes" in ops or "route công khai/ẩn danh" in ops)
        assert ("does **not** consume" in ops or "không bị trừ" in ops)
        assert ("no application-imposed PostgreSQL per-client minute quota" in clients
                or "không có quota theo phút" in clients)
        assert "Polling is charged against a PostgreSQL-shared" not in clients
        assert "PostgreSQL tính quota polling" not in clients


def test_review_r8_readmes_and_recovery_are_bilingual():
    for suffix in ("", ".vi"):
        text = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
        for phrase in (
            "RUN_SAVED_REQUEST_LOOKUP", "SAVED_REQUEST_ID", "SAVED_MODEL_ID",
            "RUN_LIVE_INFERENCE", "general_chat", "CPU mock",
        ):
            assert phrase in text, (suffix, phrase)
        assert "GET" in text and "JSON-schema" in text
    import json
    notebook = json.loads((ROOT / "notebooks/gpu_api_comparison.ipynb").read_text())
    assert len(notebook["cells"]) == 18
    config = next("".join(c["source"]) for c in notebook["cells"] if c["id"] == "gpu4-02")
    recovery = next("".join(c["source"]) for c in notebook["cells"] if c["id"] == "gpu7-10b")
    batch = next("".join(c["source"]) for c in notebook["cells"] if c["id"] == "gpu4-10")
    assert "RUN_SAVED_REQUEST_LOOKUP = False" in config
    assert "SAVED_MODEL_ID = " in config
    assert "RUN_SAVED_REQUEST_LOOKUP = False" not in recovery
    assert "mutually exclusive" in config and "mutually exclusive" in batch
    assert "_preflight([original_target])" not in recovery
    assert "_prepare_saved_lookup(original_target)" in recovery
    assert "Đã dừng đợt chạy" in batch
    assert "GET không trùng định danh" in recovery



def test_r10_static_version_badges_match_version_file_and_package():
    """CI guards manually maintained README badges against VERSION drift."""
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert version == package["project"]["version"]
    expected = f"https://img.shields.io/badge/version-{version}-orange"
    for language in ("", ".vi"):
        readme = (ROOT / f"README{language}.md").read_text(encoding="utf-8")
        assert readme.count(expected) == 1
        assert len(__import__("re").findall(
            r"https://img[.]shields[.]io/badge/version-[^)]*",
            readme
        )) == 1
        explanation = (
            "The version badge is static" if not language else
            "Badge phiên bản là giá trị tĩnh"
        )
        assert explanation in readme


def test_evidence_index_describes_version_badge_as_static_in_both_languages():
    for suffix, snippet in (
        ("", "version badge is static; CI checks"),
        (".vi", "Badge phiên bản là giá trị tĩnh; CI kiểm tra"),
    ):
        evidence = (ROOT / "docs" / ("EVIDENCE_INDEX" + suffix + ".md")).read_text()
        assert snippet.lower() in evidence.lower()
        assert "VERSION" in evidence and "pyproject.toml" in evidence


def test_preceding_ci_evidence_is_sha_scoped_in_both_languages():
    historical = "79cc786ee63494413246c8415ff7e8b99552a8b4"
    for suffix in ("", ".vi"):
        t = (ROOT / "docs" / ("EVIDENCE_INDEX" + suffix + ".md")).read_text()
        assert t.count("45040005373") == 2
        assert t.count("45040005389") == 2
        assert t.count(historical) == 2


def test_vietnamese_readme_qualification_table_has_consistent_statuses():
    t = (ROOT / "README.vi.md").read_text()
    assert "## Đặc tính vận hành và giới hạn" in t
    assert "## Bảo mật và giới hạn hiện tại" not in t
    model_table = t.split("## Danh mục model và nghiệm thu L40S", 1)[1].split(
        "Catalog công khai", 1
    )[0]
    assert model_table.count("E2E L40S PASS trong môi trường riêng") == 6
    assert "E2E L40S đạt" not in model_table
