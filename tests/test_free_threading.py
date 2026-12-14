# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Startup contract for the mandatory GIL-disabled runtime."""

from pathlib import Path

import pytest

from main import require_free_threaded_runtime


def test_application_accepts_free_threaded_runtime():
    require_free_threaded_runtime(gil_disabled=1, gil_enabled=False)


@pytest.mark.parametrize(
    ("gil_disabled", "gil_enabled"),
    [(0, False), (1, True)],
)
def test_application_rejects_runtime_without_gil_disabled_mode(gil_disabled, gil_enabled):
    with pytest.raises(RuntimeError, match="requires"):
        require_free_threaded_runtime(gil_disabled=gil_disabled, gil_enabled=gil_enabled)


def test_container_build_and_default_python_enforce_free_threading():
    project_root = Path(__file__).resolve().parents[1]
    dockerfile = (project_root / "Dockerfile").read_text(encoding="utf-8")
    entrypoint = (project_root / "docker" / "entrypoint.sh").read_text(encoding="utf-8")

    assert "3.15.2+freethreaded" in dockerfile
    assert "ENV PATH=/opt/llmwiking-venv/bin:${PATH}" in dockerfile
    assert "assert not sys._is_gil_enabled()" in dockerfile
    runtime_check = 'APP_PYTHON="${LLMWIKI_PYTHON:-/opt/llmwiking-venv/bin/python}"'
    assert entrypoint.index(runtime_check) < entrypoint.index("tailscaled --state=")
    assert 'sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled()' in entrypoint
