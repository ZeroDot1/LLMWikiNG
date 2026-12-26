# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Page Versioning / History (date-based, no git required).

Stores versions of wiki pages in .history/<slug>/ directories.
Each version is a full-page snapshot with a UTC timestamp filename.
"""

from datetime import datetime, UTC
from pathlib import Path
import re
import threading

from core.config import wiki_path

MAX_VERSIONS = 30
_HISTORY_LOCK = threading.Lock()


def history_dir(wiki: str, slug: str) -> Path:
    root = wiki_path(wiki).resolve()
    history_root = root / ".history"
    if not history_root.resolve().is_relative_to(root):
        raise ValueError("History directory must remain inside the wiki bundle")
    normalized = slug.removesuffix(".md").replace("\\", "/")
    parts = normalized.split("/")
    if not normalized or any(part in {"", ".", ".."} for part in parts):
        raise ValueError("Invalid concept ID for page history")
    d = history_root.joinpath(*parts).resolve()
    if not d.is_relative_to(history_root.resolve()):
        raise ValueError("Page history path leaves the wiki history directory")
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_version(wiki: str, slug: str, content: str) -> Path:
    with _HISTORY_LOCK:
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        d = history_dir(wiki, slug)
        target = d / f"{ts}.md"
        target.write_text(content, encoding="utf-8")
        versions = sorted(d.glob("*.md"), reverse=True)
        for old in versions[MAX_VERSIONS:]:
            old.unlink(missing_ok=True)
        return target


def list_versions(wiki: str, slug: str) -> list[dict]:
    files = sorted(history_dir(wiki, slug).glob("*.md"), reverse=True)
    return [
        {
            "id": f.stem,
            "timestamp": f.stem,
            "size": f.stat().st_size,
        }
        for f in files
    ]


def get_version(wiki: str, slug: str, version_id: str) -> str | None:
    if not re.fullmatch(r"\d{8}T\d{6}Z", version_id):
        return None
    p = history_dir(wiki, slug) / f"{version_id}.md"
    if p.exists():
        return p.read_text(encoding="utf-8")
    return None
