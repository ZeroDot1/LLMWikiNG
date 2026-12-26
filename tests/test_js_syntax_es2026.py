"""Automated Node.js syntax check for all ES2026 JS modules in site/js/ and static/js/."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_all_js_files_pass_node_check():
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    js_files = sorted((ROOT / "site" / "js").glob("*.js")) + sorted((ROOT / "static" / "js").glob("*.js"))
    assert js_files, "No JS files found"
    for js_file in js_files:
        res = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
        assert res.returncode == 0, f"node --check failed for {js_file.relative_to(ROOT)}: {res.stderr}"
