#!/usr/bin/env bash
# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME_DIR="$PROJECT_DIR/.runtime"
UV_INSTALL_DIR="$RUNTIME_DIR/uv-bootstrap"
UV_BIN="$(command -v uv 2>/dev/null || true)"

if [[ -z "$UV_BIN" ]]; then
    BOOTSTRAP_PYTHON=""
    for candidate in "$(command -v python3.15t 2>/dev/null || true)" "$(command -v python3.15 2>/dev/null || true)" "$(command -v python3 2>/dev/null || true)"; do
        [[ -x "$candidate" ]] || continue
        if "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' 2>/dev/null; then
            BOOTSTRAP_PYTHON="$candidate"
            break
        fi
    done
    if [[ -z "$BOOTSTRAP_PYTHON" ]]; then
        echo "Python 3.10+ or uv is required only to bootstrap the free-threaded runtime." >&2
        exit 1
    fi
    mkdir -p "$RUNTIME_DIR"
    if [[ ! -x "$UV_INSTALL_DIR/bin/python" ]]; then
        "$BOOTSTRAP_PYTHON" -m venv "$UV_INSTALL_DIR"
    fi
    "$UV_INSTALL_DIR/bin/python" -m pip install --upgrade uv
    UV_BIN="$UV_INSTALL_DIR/bin/uv"
fi

export UV_PYTHON_INSTALL_DIR="$RUNTIME_DIR/python"
export UV_CACHE_DIR="$RUNTIME_DIR/cache"
"$UV_BIN" python install 3.15.2+freethreaded
"$UV_BIN" venv --clear --seed --python 3.15.2+freethreaded "$RUNTIME_DIR/venv315t"
"$UV_BIN" pip install --python "$RUNTIME_DIR/venv315t/bin/python" -r "$PROJECT_DIR/requirements.txt"

"$RUNTIME_DIR/venv315t/bin/python" -c 'import sys,sysconfig; assert sysconfig.get_config_var("Py_GIL_DISABLED") == 1 and not sys._is_gil_enabled(); import fastapi,uvicorn,multipart,jinja2,markdown,yaml,argon2,itsdangerous,mcp,sse_starlette,frontmatter,pypdf,watchdog,aiosqlite,httpx; assert not sys._is_gil_enabled()'
printf 'Ready: %s\n' "$RUNTIME_DIR/venv315t/bin/python"
