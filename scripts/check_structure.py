"""CPU-only source contract checks, with no model/network/GPU imports."""
import json
import tomllib
from pathlib import Path

from nbformat.validator import iter_validate

root = Path(__file__).resolve().parents[1]
version = (root / "VERSION").read_text().strip()
assert version == tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
for required in ("README.md", "README.vi.md", "docs/API_CONTRACT.md", "docs/API_CONTRACT.vi.md",
                 "db/migrations/0001_initial.sql", "modal_app.py",
                 "src/multi_model_llm_text_ai_inference/security_monitor.py",
                 "scripts/deployment/rotate_api_tokens.py",
                 "docs/TOKEN_ROTATION.md", "docs/TOKEN_ROTATION.vi.md",
                 ".circleci/config.yml", ".github/workflows/ci.yml", ".github/ISSUE_TEMPLATE/config.yml",
                 ".github/PULL_REQUEST_TEMPLATE/pull_request.md",
                 ".github/PULL_REQUEST_TEMPLATE/pull_request.vi.md",
                 "SUPPORT.md", "SUPPORT.vi.md",
                 "docs/README.md", "docs/README.vi.md",
                 "MODEL_LICENSE.md", "MODEL_LICENSE.vi.md", "docs/VALIDATION.md", "docs/VALIDATION.vi.md"):
    assert (root / required).is_file(), required
for notebook in (root / "notebooks").glob("*.ipynb"):
    document = json.loads(notebook.read_text(encoding="utf-8"))
    assert document["nbformat"] == 4
    assert not list(iter_validate(document)), "Notebook has invalid raw nbformat schema"
    cells = document["cells"]
    assert any(cell["cell_type"] == "code" for cell in cells)
    for index, cell in enumerate(cells):
        if cell["cell_type"] != "code":
            continue
        assert index > 0 and cells[index - 1]["cell_type"] == "markdown"
        source = "".join(cell["source"])
        assert not any(item in source for item in (
            "urllib.request.urlopen(", "requests.post(", "httpx.post(",
            "modal.Function", "modal.App")), notebook.name
        # CI checks the GPU API notebook with network sockets blocked.
        if notebook.name != "gpu_api_comparison.ipynb":
            assert "RUN_LIVE_INFERENCE" not in source, notebook.name
print("Source structure OK; no runtime inference invoked")
