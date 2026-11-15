"""Offline publication checks for public EN/VI documentation and source metadata."""
from __future__ import annotations

import json
import re
import shutil

import pytest
import tomllib
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from multi_model_llm_text_ai_inference import __version__
from multi_model_llm_text_ai_inference.database import SCHEMA_REVISION

ROOT = Path(__file__).resolve().parents[1]
LOCAL_LINK = re.compile(r"(?<!!)\[[^\]\n]+\]\(([^)]+)\)")


def require_final_readmes() -> None:
    assert (ROOT / "README.md").is_file() and (ROOT / "README.vi.md").is_file(), (
        "The published source must include both README languages"
    )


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


def test_public_version_and_migration_references_match_source():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert version == package["project"]["version"] == "1.0.0"
    assert __version__ == version
    migrations = list((ROOT / "db" / "migrations" / "versions").glob(SCHEMA_REVISION + "_*.py"))
    assert len(migrations) == 1
    assert migrations[0].is_file()
    require_final_readmes()
    for language in ("", ".vi"):
        readme = (ROOT / f"README{language}.md").read_text(encoding="utf-8")
        deployment = (ROOT / "docs" / f"DEPLOYMENT{language}.md").read_text(
            encoding="utf-8"
        )
        acceptance = (ROOT / "docs" / f"VALIDATION{language}.md").read_text(
            encoding="utf-8"
        )
        assert version in readme
        assert SCHEMA_REVISION in deployment and SCHEMA_REVISION in acceptance
        # Historic counts become misleading after adding new test cases.
        assert "70 tests" not in readme
        assert "70 bài test" not in readme


def test_readmes_include_four_canonical_models():
    require_final_readmes()
    expected = ("qwen3p8_flash_next", "ornith_1_5_35b_a3b",
                "nanbeige4_3_33b", "muse_glimmer_30b")
    for suffix in ("", ".vi"):
        text = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
        assert all(model_id in text for model_id in expected)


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
    marker = ROOT / ".github/ISSUE_TEMPLATE/config.yml"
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
        else:
            peer = doc.with_name(doc.stem + ".vi.md")
        text = doc.read_text(encoding="utf-8")
        assert peer.is_file(), f"Missing translation for {doc.relative_to(ROOT)}"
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
        notes = (ROOT / f"MODEL_LICENSE{lang}.md").read_text(encoding="utf-8")
        model = (ROOT / f"MODEL_LICENSE{lang}.md").read_text(
            encoding="utf-8")
        assert "MIT" in notes and "Qwen Community License 1.0" in model
        assert "Apache-2.0" in model
        for key in ("qwen3p8_flash_next", "ornith_1_5_35b_a3b",
                    "nanbeige4_3_33b", "muse_glimmer_30b"):
            assert key in model
    assert "model weight" in (ROOT / "MODEL_LICENSE.md").read_text()


def test_github_governance_and_readme_badges_present():
    require_complete_documentation_milestone()
    require_final_readmes()
    root = ROOT / ".github"
    assert (root / "workflows/ci.yml").is_file()
    workflow = (root / "workflows/ci.yml").read_text(encoding="utf-8")
    trigger = workflow.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
    assert trigger.strip() == "workflow_dispatch:"
    circleci = (ROOT / ".circleci/config.yml").read_text(encoding="utf-8")
    assert "cpu-validation:" in circleci
    assert 'python-version: ["3.11", "3.12"]' in circleci
    assert "image: postgres:15" in circleci
    assert "clean-quickstart:" in circleci
    assert (root / "dependabot.yml").is_file()
    assert (root / "CODEOWNERS").is_file()
    assert (root / "ISSUE_TEMPLATE/config.yml").is_file()
    for stem in ("bug_report", "feature_request", "documentation", "question"):
        for lang in ("", ".vi"):
            assert (root / "ISSUE_TEMPLATE" / f"{stem}{lang}.md").is_file()
    for lang in ("", ".vi"):
        readme = (ROOT / f"README{lang}.md").read_text(encoding="utf-8")
        assert f"version-{__version__}" in readme
        assert "inference-CPU%20mock" in readme
        assert f"docs/README{lang}.md" in readme


def test_missing_required_config_is_an_error_not_a_historical_skip(
    tmp_path, monkeypatch,
):
    """A deleted protected file must not turn off publication checks."""
    monkeypatch.setattr(__import__(__name__, fromlist=["ROOT"]), "ROOT", tmp_path)
    with pytest.raises(AssertionError, match="Required GitHub issue configuration"):
        require_complete_documentation_milestone()


def test_missing_translation_and_broken_link_are_detected(tmp_path, monkeypatch):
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
    monkeypatch.setattr(__import__(__name__, fromlist=["ROOT"]), "ROOT", tmp_path)
    with pytest.raises(AssertionError):
        test_github_named_templates_have_real_language_selection_urls()


def test_readme_architecture_and_evidence_agree_on_gpu_scope():
    require_final_readmes()
    for suffix, provenance in (("", "The historical GPU records do not include the deployment commit SHA."),
                               (".vi", "Dữ liệu GPU lịch sử không bao gồm SHA của commit triển khai.")):
        architecture = (ROOT / "docs" / f"ARCHITECTURE{suffix}.md").read_text(encoding="utf-8")
        config = (ROOT / "docs" / f"MODEL_CONFIGURATION{suffix}.md").read_text(
            encoding="utf-8"
        )
        evidence = (ROOT / "docs" / f"VALIDATION{suffix}.md").read_text(
            encoding="utf-8"
        )
        readme = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
        assert "Q8_0" in architecture
        assert "L40S" in architecture and "GPU" in architecture
        assert "(../notebooks/gpu_api_comparison.ipynb)" in evidence
        assert f"(BENCHMARK{suffix}.md)" in evidence
        assert "L40S" in evidence and "PostgreSQL" in evidence
        benchmark = (ROOT / "docs" / f"BENCHMARK{suffix}.md").read_text(encoding="utf-8")
        assert provenance in benchmark
        assert "CircleCI" in evidence and "CircleCI" in benchmark
        assert provenance not in evidence
        assert "model_configs" in readme and "model_configs" in config
        assert "No actual LLM has been loaded or benchmarked" not in architecture
        assert "Chưa tải hoặc benchmark LLM thật" not in architecture
        assert "These options have not been tested against actual GPU engines" not in config
        assert "chưa nghiệm thu engine GPU" not in config


def test_legacy_release_csv_is_withdrawn_and_notebook_can_export_metrics():
    notebook = ROOT / "notebooks/gpu_api_comparison.ipynb"
    legacy_path = "/releases/download/v1.0.0/gpu_comparison_metrics.csv"
    for pattern in ("*.md", "*.ipynb"):
        for path in ROOT.rglob(pattern):
            if any(part.startswith(".") for part in path.relative_to(ROOT).parts[:-1]
                   if part not in {".github", ".circleci"}):
                continue
            assert legacy_path not in path.read_text(encoding="utf-8"), path

    cells = json.loads(notebook.read_text(encoding="utf-8"))["cells"]
    code = "\n".join("".join(cell["source"]) for cell in cells if cell["cell_type"] == "code")
    assert 'METRICS_CSV_PATH = "gpu_comparison_metrics.csv"' in code
    assert "EXPORT_METRICS_CSV = False" in code
    assert "if EXPORT_METRICS_CSV:" in code


def test_documentation_consistency():
    require_final_readmes()
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    vietnamese = (ROOT / "README.vi.md").read_text(encoding="utf-8")
    assert "ActiveRecord" in english and "BigDecimal" in english
    assert "effective_confirmed" in english and "effective_confirmed" in vietnamese
    for lang in ("", ".vi"):
        evidence = (ROOT / "docs" / f"VALIDATION{lang}.md").read_text(
            encoding="utf-8"
        )
        assert evidence.count("../.circleci/config.yml") == 1
        assert "GitHub Actions" in evidence
        assert "cpu-validation" in evidence and "PostgreSQL" in evidence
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
        assert SCHEMA_REVISION in troubleshooting
        assert "20261117_0002" not in troubleshooting
        assert "HTTP 429 quota" not in troubleshooting
        assert "HTTP 429 vì quota" not in troubleshooting


def test_readme_and_policy_alignment():
    for lang in ("", ".vi"):
        readme = (ROOT / f"README{lang}.md").read_text(encoding="utf-8")
        ops = (ROOT / "docs" / f"OPERATIONS{lang}.md").read_text(encoding="utf-8")
        clients = (ROOT / "docs" / f"CLIENT_INTEGRATION{lang}.md").read_text(
            encoding="utf-8"
        )
        evidence = (ROOT / "docs" / f"VALIDATION{lang}.md").read_text(
            encoding="utf-8"
        )
        assert "purpose=general_chat" in readme
        assert "response_format.type=text" in readme
        assert "HTTP 422" in readme
        assert "GET /v1/models" in readme and "Bearer" in readme
        assert "git rev-parse HEAD" in evidence
        assert "v1.0.0" in evidence
        assert ("public/anonymous routes" in ops or "route công khai/ẩn danh" in ops)
        assert ("does **not** consume" in ops or "không bị trừ" in ops)
        assert ("no application-imposed PostgreSQL per-client minute quota" in clients
                or "không có quota theo phút" in clients)
        assert "Polling is charged against a PostgreSQL-shared" not in clients
        assert "PostgreSQL tính quota polling" not in clients


def test_readmes_document_recovery_and_mock_boundary():
    for suffix in ("", ".vi"):
        text = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
        for term in ("RUN_MODE", "SAVED_REQUEST_ID", "SAVED_MODEL_ID", "general_chat",
                     "CPU mock", "GET", "JSON-schema"):
            assert term in text, (suffix, term)



def test_readme_version_badges_match_release():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    for suffix in ("", ".vi"):
        readme = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
        versions = re.findall(r"https://img[.]shields[.]io/badge/version-([^-?/)]+)", readme)
        assert versions == [version]


def test_ci_evidence_is_revision_scoped_in_both_languages():
    for suffix in ("", ".vi"):
        text = (ROOT / "docs" / ("VALIDATION" + suffix + ".md")).read_text()
        assert "git rev-parse HEAD" in text
        assert "git rev-parse v1.0.0^{commit}" in text
        scope = "không chứng nhận revision khác" if suffix else "does not certify another revision"
        assert scope in text


def test_readme_quantization_matches_canonical_registry():
    from multi_model_llm_text_ai_inference.registry import MODELS
    for suffix in ("", ".vi"):
        t = (ROOT / f"README{suffix}.md").read_text()
        rows = [line for line in t.splitlines() if line.startswith("| `") and
                line.split("|")[1].strip().strip("`") in MODELS]
        assert len(rows) == 4
        for row in rows:
            fields = row.split("|")
            model = MODELS[fields[1].strip().strip("`")]
            assert fields[3].strip().strip("`") == model.quantization
        assert "RUN_MODE" in t


def test_ornith_documentation_uses_canonical_configuration():
    for suffix in ("", ".vi"):
        catalog = (ROOT / "docs" / f"MODEL_CATALOG{suffix}.md").read_text()
        deployment = (ROOT / "docs" / f"DEPLOYMENT{suffix}.md").read_text()
        assert "Ornith-1.5-35B-Q8_0.gguf" in catalog
        assert "12393612fd4f730ff5aadc23e9b8f9648aa49ceb" in catalog
        assert "LLM_TEXT_DATABASE_URL" in deployment
        assert "LLM_TEXT_MODE=modal" in deployment
        assert "multi-model-llm-text-ornith-weights" in deployment


def test_evidence_index_references_reproducible_checks():
    for suffix in ("", ".vi"):
        evidence = (ROOT / "docs" / ("VALIDATION" + suffix + ".md")).read_text()
        assert "pip list --format=freeze" in evidence
        assert "Python 3.11/3.12" in evidence
        assert SCHEMA_REVISION in evidence
        assert "../tests/test_postgresql_live.py" in evidence
        assert "../notebooks/gpu_api_comparison.ipynb" in evidence


def test_public_entrypoint_paths_use_descriptive_names():
    assert {p.name for p in ROOT.glob("modal_gpu_*.py")} == {
        f"modal_gpu_{name}.py" for name in ("muse", "nanbeige", "ornith", "qwen")
    }
    for name in ("muse", "nanbeige", "ornith", "qwen"):
        assert (ROOT / f"modal_gpu_{name}.py").is_file()
        assert not (ROOT / f"modal_gpu_{name}_p2.py").exists()
    for suffix in ("", ".vi"):
        assert (ROOT / "docs" / f"MODEL_CATALOG{suffix}.md").is_file()
        assert not (ROOT / "docs" / f"GPU_ORNITH_P2{suffix}.md").exists()


def test_public_evidence_omits_private_workflow_identifiers():
    for suffix in ("", ".vi"):
        for name in ("VALIDATION",):
            text = (ROOT / "docs" / f"{name}{suffix}.md").read_text(encoding="utf-8")
            assert not re.search(r"/actions/runs/\d+", text)
            assert not re.search(r"app[.]circleci[.]com/workflow/", text)
            assert not re.search(r"\b[0-9a-f]{40}\b", text)
            assert not re.search(r"\b[0-9]{10,}\b", text)


def test_readme_chat_completions_and_release_evidence_navigation():
    for suffix in ("", ".vi"):
        readme = (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")
        evidence = (ROOT / "docs" / f"VALIDATION{suffix}.md").read_text(encoding="utf-8")
        recipes = (ROOT / "docs" / f"CLIENT_INTEGRATION{suffix}.md").read_text().split("<!-- local-quickstart-recipes -->", 1)[1]
        assert "/v1/chat/completions" in recipes.split("```bash", 2)[2]
        assert "/v1/jobs/generations" in recipes.split("```bash", 2)[1]
        assert "Idempotency-Key" in readme
        assert "https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference/releases/tag/v1.0.0" in evidence


def test_chat_replay_examples_are_checked_in_both_ci_providers():
    for suffix in ("", ".vi"):
        recipes = (ROOT / "docs" / f"CLIENT_INTEGRATION{suffix}.md").read_text().split("<!-- local-quickstart-recipes -->", 1)[1]
        chat = recipes.split(chr(96) * 3 + "bash", 2)[2]
        assert "CHAT_IDEMPOTENCY_KEY" in chat and "CHAT REPLAY PASS" in chat
    for path in (".circleci/config.yml", ".github/workflows/ci.yml"):
        config = (ROOT / path).read_text(encoding="utf-8")
        assert "n == 2" in config and "CHAT REPLAY PASS" in config

def test_landing_describes_shared_gateway_and_four_primary_models():
    from multi_model_llm_text_ai_inference.landing import render_landing
    for language in ("en", "vi"):
        page = render_landing(language)
        assert all(model in page for model in ("qwen3p8_flash_next",
            "ornith_1_5_35b_a3b", "nanbeige4_3_33b", "muse_glimmer_30b"))
        assert "modal" in page
        assert "CPU mock" in page or "CPU MOCK" in page
        assert "Three primary models" not in page and "Ba model chính" not in page
