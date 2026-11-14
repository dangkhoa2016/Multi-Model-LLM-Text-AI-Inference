"""CPU-only source contract checks, with no model/network/GPU imports."""
from pathlib import Path

root = Path(__file__).resolve().parents[1]
assert (root / "VERSION").read_text().strip() == "1.0.0"
for required in ("README.md", "README.vi.md", "docs/API_CONTRACT.md", "docs/API_CONTRACT.vi.md",
                 "db/migrations/0001_initial.sql", "modal_app.py",
                 "src/multi_model_llm_text_ai_inference/security_monitor.py",
                 "scripts/deployment/rotate_api_tokens.py",
                 "docs/TOKEN_ROTATION.md", "docs/TOKEN_ROTATION.vi.md"):
    assert (root / required).is_file(), required
for notebook in (root / "notebooks").glob("*.ipynb"):
    text = notebook.read_text()
    assert "RUN_LIVE_INFERENCE" in text
    assert "False" in text
print("Source structure OK; no runtime inference invoked")
