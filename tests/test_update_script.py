"""Safety checks for the shell updater's dependency preflight."""

import os
import shutil
import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)


def test_dependency_install_failure_does_not_replace_checkout(tmp_path: Path) -> None:
    """The current code must remain checked out if target dependencies fail."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    update_script = tmp_path / "update.sh"
    shutil.copy2(PROJECT_ROOT / "update.sh", update_script)
    reset_marker = tmp_path / "reset-called"
    install_marker = tmp_path / "install-called"

    _write_executable(
        bin_dir / "git",
        """#!/bin/bash
case "$1:$2" in
  rev-parse:--git-dir) exit 0 ;;
  remote:get-url) echo https://example.invalid/repo.git ;;
  diff:--quiet) exit 0 ;;
  fetch:origin) exit 0 ;;
  show:origin/main:VERSION) echo 9.9.9 ;;
  show:origin/main:requirements.txt) echo fake-dependency ;;
  reset:--mixed) touch "$RESET_MARKER" ;;
  restore:*) touch "$RESET_MARKER" ;;
  *) exit 0 ;;
esac
""",
    )
    _write_executable(
        bin_dir / "python3.15",
        """#!/bin/bash
if [[ "$1" == "-c" ]]; then exit 0; fi
if [[ "$1:$2:$3" == "-m:pip:--version" ]]; then exit 0; fi
if [[ "$1:$2:$3" == "-m:pip:install" ]]; then
  touch "$INSTALL_MARKER"
  exit 23
fi
exit 0
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["RESET_MARKER"] = str(reset_marker)
    env["INSTALL_MARKER"] = str(install_marker)
    env["LLMWIKING_BACKUP_DIR"] = str(tmp_path / "backup")

    result = subprocess.run(
        ["bash", str(update_script)],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert install_marker.exists(), result.stdout + result.stderr
    assert not reset_marker.exists(), "git reset ran despite failed dependency installation"
    assert "bisheriger Quellcode bleibt aktiv" in result.stdout + result.stderr
