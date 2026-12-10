"""Safety checks for the shell updater's dependency preflight."""

import os
import shutil
import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_update_script_reports_restart_request_without_claiming_success() -> None:
    source = (PROJECT_ROOT / "update.sh").read_text(encoding="utf-8")
    assert 'echo "LLMWIKING_RESTART_REQUESTED=1"' in source
    assert "Webserver-Neustart angefordert" in source
    assert "Der Neustart wurde nur angefordert; die neue Instanz wurde hier nicht verifiziert." in source
    assert "Der Webserver wurde neu gestartet – der neue Code ist jetzt aktiv." not in source


def test_update_script_excludes_live_user_state_from_checkout_restore() -> None:
    source = (PROJECT_ROOT / "update.sh").read_text(encoding="utf-8")
    for path in ("config.json", ".agy.yaml", "data/**", "wikis/**", "raw/**", "output_docs/**", "scratch/**"):
        assert f":(exclude){path}" in source
    assert 'cp -rf "$BACKUP_DIR/data/"* data/' not in source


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
  show:origin/main:VERSION:) echo 9.9.9 ;;
  show:origin/main:requirements.txt:) echo fake-dependency ;;
  reset:--mixed) touch "$RESET_MARKER" ;;
  restore:*) touch "$RESET_MARKER" ;;
  *) exit 0 ;;
esac
""",
    )
    _write_executable(
        bin_dir / "python3.15t",
        """#!/bin/bash
if [[ "$1" == "-c" ]]; then exit 1; fi
exit 1
""",
    )
    _write_executable(
        bin_dir / "python3.15",
        """#!/bin/bash
if [[ "$1" == "-c" ]]; then exit 0; fi
if [[ "$1:$2:$3" == "-m:pip:--version" ]]; then exit 0; fi
if [[ "$1:$2:$3" == "-m:pip:install" ]]; then
  if [[ "$*" == *--user* ]]; then
    touch "$USER_INSTALL_MARKER"
    exit 24
  fi
  touch "$INSTALL_MARKER"
  exit 23
fi
exit 0
""",
    )
    _write_executable(
        bin_dir / "uv",
        """#!/bin/bash
case "$1:$2" in
  python:install) exit 0 ;;
  venv:*)
    target="${@: -1}"
    mkdir -p "$target/bin"
    cat > "$target/bin/python" <<'PYTHON'
#!/bin/bash
if [[ "$1" == "-c" ]]; then exit 0; fi
if [[ "$1:$2:$3" == "-m:pip:--version" ]]; then exit 0; fi
if [[ "$1:$2:$3" == "-m:pip:install" ]]; then
  if [[ "$*" == *--user* ]]; then
    touch "$USER_INSTALL_MARKER"
    exit 24
  fi
  touch "$INSTALL_MARKER"
  exit 23
fi
exit 0
PYTHON
    chmod +x "$target/bin/python"
    exit 0
    ;;
esac
exit 1
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["RESET_MARKER"] = str(reset_marker)
    env["INSTALL_MARKER"] = str(install_marker)
    user_install_marker = tmp_path / "user-install-called"
    env["USER_INSTALL_MARKER"] = str(user_install_marker)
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
    assert not user_install_marker.exists(), "isolated .runtime venv must not use pip --user"
    assert not reset_marker.exists(), "git reset ran despite failed dependency installation"
    assert "bisheriger Quellcode bleibt aktiv" in result.stdout + result.stderr


def test_update_check_ignores_fetch_output_and_does_not_persist_token(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    update_script = tmp_path / "update.sh"
    shutil.copy2(PROJECT_ROOT / "update.sh", update_script)
    git_calls = tmp_path / "git-calls"
    auth_value = tmp_path / "auth-header"

    _write_executable(
        bin_dir / "git",
        """#!/bin/bash
printf '%s\n' "$*" >> "$GIT_CALLS"
case "$1:$2:$3" in
  rev-parse:--git-dir:) exit 0 ;;
  remote:get-url:origin) echo https://github.com/ZeroDot1/LLMWikiNG.git ;;
  fetch:origin:)
    [[ -n "${GIT_CONFIG_VALUE_0:-}" ]] && printf '%s' "$GIT_CONFIG_VALUE_0" > "$AUTH_FILE"
    echo 'From https://github.com/ZeroDot1/LLMWikiNG'
    exit 0
    ;;
  show:origin/main:VERSION:) printf '3.3.1.0\n' ;;
  *) exit 0 ;;
esac
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["GITHUB_TOKEN"] = "test-secret-token"
    env["GIT_CALLS"] = str(git_calls)
    env["AUTH_FILE"] = str(auth_value)
    env["LLMWIKING_BACKUP_DIR"] = str(tmp_path / "backup")
    (tmp_path / "VERSION").write_text("3.3.1.0\n", encoding="utf-8")

    result = subprocess.run(
        ["bash", str(update_script), "--check"],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "LLMWikiNG ist aktuell (3.3.1.0)" in output
    assert "test-secret-token" not in output
    assert auth_value.exists(), "Expected transient Git authorization header during fetch"
    assert "remote set-url" not in git_calls.read_text(encoding="utf-8")
