#!/usr/bin/env python3
# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migrate Markdown concepts and reserved files to current OKF conventions."""

from __future__ import annotations

import asyncio
import os
import re
import sys
import sysconfig
from datetime import date, datetime, time, timezone
from pathlib import Path
from urllib.parse import quote

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPT_DIR / "backend"))
WIKI_DIR = Path(os.environ.get("LLMWIKI_WIKI_DIR", SCRIPT_DIR / "wiki"))
RESERVED_NAMES = {"index.md", "log.md"}
PRODUCER = "process:llmwiking-okf-migration"


def convert_links(content: str, bundle_relative: bool = True) -> str:
    """Convert legacy ``[[page]]`` links to Markdown links."""
    def replace(match: re.Match[str]) -> str:
        target = match.group(1).strip()
        if not target:
            return match.group(0)
        if not target.lower().endswith(".md"):
            target += ".md"
        target_path = Path(target)
        label = target_path.stem.replace("-", " ").replace("_", " ").title()
        path = "/" + quote(target.replace("\\", "/").lstrip("/"), safe="/-._~") if bundle_relative else quote(target.replace("\\", "/"), safe="/-._~")
        return f"[{label}]({path})"

    return re.sub(r"\[\[(.*?)\]\]", replace, content)


def _frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    match = re.match(r"\A---[ \t]*\r?\n(.*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", text, re.DOTALL)
    if not match:
        raise ValueError("opening frontmatter delimiter has no closing delimiter")
    from services.okf import load_okf_yaml
    metadata = load_okf_yaml(match.group(1)) or {}
    if not isinstance(metadata, dict):
        raise ValueError("Frontmatter must be a YAML mapping")
    return metadata, text[match.end():]


def _iso_datetime(value: object) -> str:
    """Convert legacy date/datetime values to timezone-explicit ISO 8601."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, time.min)
    elif isinstance(value, str):
        raw = value.strip()
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            parsed = datetime.combine(date.fromisoformat(raw), time.min)
    else:
        raise ValueError("legacy created value must be an ISO date or datetime")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.isoformat().replace("+00:00", "Z")


def ensure_okf_frontmatter(text: str, filename: str) -> str:
    """Ensure the required concept type and migrate recognized legacy fields."""
    if Path(filename).name in RESERVED_NAMES:
        return text

    metadata, body = _frontmatter(text)
    changed = not text.startswith("---")
    if not isinstance(metadata.get("type"), str) or not metadata["type"].strip():
        metadata["type"] = "Concept"
        changed = True

    # Convert known legacy provenance without discarding unrelated extensions.
    if "created" in metadata and "generated" not in metadata:
        try:
            metadata["generated"] = {"by": PRODUCER, "at": _iso_datetime(metadata["created"])}
            del metadata["created"]
            changed = True
        except ValueError:
            # Keep unparseable legacy data intact for manual repair.
            pass
    if "source" in metadata and "sources" not in metadata:
        source = metadata["source"]
        if isinstance(source, str) and source.strip():
            resource = source.strip()
            if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", resource):
                resource = "/references/" + quote(resource.lstrip("/"), safe="/-._~")
            metadata["sources"] = [{"resource": resource}]
            del metadata["source"]
            changed = True

    converted_body = convert_links(body)
    changed = changed or converted_body != body
    if not changed:
        return text

    yaml_text = yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True).rstrip()
    return f"---\n{yaml_text}\n---\n\n{converted_body.lstrip(chr(10))}"


def _migrate_file_sync(filepath: Path) -> bool:
    """Migrate one Markdown file; called through asyncio.to_thread."""
    if filepath.name in RESERVED_NAMES:
        return False
    try:
        original = filepath.read_text(encoding="utf-8")
        updated = ensure_okf_frontmatter(original, filepath.name)
        if updated == original:
            return False
        filepath.write_text(updated, encoding="utf-8")
        print(f"Migrated: {filepath}")
        return True
    except (OSError, UnicodeError, yaml.YAMLError, ValueError) as exc:
        print(f"Could not migrate {filepath}: {exc}", file=sys.stderr)
        return False


async def main() -> None:
    if (
        sys.version_info[:2] != (3, 15)
        or sysconfig.get_config_var("Py_GIL_DISABLED") != 1
        or sys._is_gil_enabled()
    ):
        raise RuntimeError("OKF migration requires CPython 3.15 Free-Threaded with the GIL disabled")
    print("Legacy Markdown metadata migration — LLMWikiNG")
    print(f"Wiki directory: {WIKI_DIR}")
    if not await asyncio.to_thread(WIKI_DIR.is_dir):
        print(f"Wiki directory not found: {WIKI_DIR}", file=sys.stderr)
        raise SystemExit(1)

    paths = await asyncio.to_thread(lambda: [
        path for path in WIKI_DIR.rglob("*.md")
        if not any(part.startswith(".") for part in path.relative_to(WIKI_DIR).parts)
    ])
    count = 0
    for offset in range(0, len(paths), 8):
        batch = paths[offset:offset + 8]
        count += sum(await asyncio.gather(*(
            asyncio.to_thread(_migrate_file_sync, path) for path in batch
        )))
    print(f"Migrated {count} file(s)." if count else "All concept files already follow the migration rules.")


if __name__ == "__main__":
    asyncio.run(main())
