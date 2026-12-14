#!/usr/bin/env bash
# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail

APP_PORT="${PORT:-8080}"
APP_HOST="${HOST:-0.0.0.0}"
TS_STATE_DIR="${TS_STATE_DIR:-/var/lib/tailscale}"
TS_SERVE_CONFIG="${TS_SERVE_CONFIG:-/config/tailscale/serve.json}"
TS_AUTHKEY="${TS_AUTHKEY:-}"
TS_HOSTNAME="${TS_HOSTNAME:-}"

APP_PYTHON="${LLMWIKI_PYTHON:-/opt/llmwiking-venv/bin/python}"
if [ ! -x "$APP_PYTHON" ]; then
  echo "Free-threaded Python runtime missing at $APP_PYTHON" >&2
  exit 1
fi
if ! "$APP_PYTHON" -c 'import sys,sysconfig; raise SystemExit(sys.version_info < (3, 15) or sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled())'; then
  echo "LLMWikiNG container requires GIL-disabled free-threaded CPython." >&2
  exit 1
fi

# The UGOS Compose profile opts in to this guard so a mistaken or empty bind
# mount cannot silently start a blank wiki against the wrong NAS directory.
if [ "${LLMWIKI_REQUIRE_EXISTING_WIKI:-0}" = "1" ]; then
  if ! "${LLMWIKI_PYTHON:-/opt/llmwiking-venv/bin/python}" -c '
import json
from pathlib import Path
import sys

root = Path("/app/wikis")
registry = Path("/app/data/wikis.json")
index = root / "main" / "index.md"
try:
    wikis = json.loads(registry.read_text(encoding="utf-8"))
except (OSError, json.JSONDecodeError):
    wikis = None
valid = (
    isinstance(wikis, list)
    and bool(wikis)
    and index.is_file()
    and all(
        isinstance(wiki, dict)
        and isinstance(wiki.get("slug"), str)
        and (root / wiki["slug"]).is_dir()
        for wiki in wikis
    )
)
if not valid:
    print(
        "Refusing startup: existing LLMWikiNG data was not found in "
        "/app/data and /app/wikis. Check the NAS bind mounts for "
        "/volume1/docker/llmwiking-llmwiking-1.",
        file=sys.stderr,
    )
    raise SystemExit(1)
'; then
    exit 1
  fi
fi

mkdir -p "$TS_STATE_DIR" "$(dirname "$TS_SERVE_CONFIG")"

# Start tailscaled daemon in background
if [ -c /dev/net/tun ]; then
  tailscaled --state="$TS_STATE_DIR/tailscaled.state" \
             --statedir="$TS_STATE_DIR" &
else
  # Userspace fallback if TUN device is unavailable
  tailscaled --tun=userspace-networking \
             --state="$TS_STATE_DIR/tailscaled.state" \
             --statedir="$TS_STATE_DIR" &
fi

sleep 2

# Initial Tailscale authentication if TS_AUTHKEY environment variable is provided
if [ -n "$TS_AUTHKEY" ]; then
  TS_UP_CMD=(tailscale up --authkey="$TS_AUTHKEY" --accept-dns=true)
  if [ -n "$TS_HOSTNAME" ]; then
    TS_UP_CMD+=(--hostname="$TS_HOSTNAME")
  fi
  if [ -n "${TS_EXTRA_ARGS:-}" ]; then
    TS_UP_CMD+=(${TS_EXTRA_ARGS:-})
  fi
  "${TS_UP_CMD[@]}" || true
fi

# Execute application if passed as arguments, or default entry point
if [ "$#" -gt 0 ]; then
  if [ "$1" = "python" ] || [ "$1" = "python3" ] || [ "$1" = "python3.15" ] || [ "$1" = "python3.15t" ]; then
    set -- "$APP_PYTHON" "${@:2}"
  fi
  exec "$@"
else
  exec "$APP_PYTHON" run.py --port "$APP_PORT" --host "$APP_HOST"
fi
