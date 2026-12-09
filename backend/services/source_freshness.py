# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compare dated OKF source citations with newer dates recorded in one wiki.

This is an advisory signal: a later ``last_modified`` value indicates that a
page records a newer source revision, but does not prove that the cited claim
is false or that the source contents changed.
"""

from __future__ import annotations

import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any

_INDEX_LOCK = threading.RLock()
_MAX_FRONTMATTER_BYTES = 1_048_576


def _read_source_metadata(path: Path) -> dict[str, Any]:
    """Read bounded frontmatter only; never load a page's full body for indexing."""
    from services.okf import load_okf_yaml

    try:
        parts: list[str] = []
        size = 0
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            if stream.readline().rstrip("\r\n") != "---":
                return {}
            for line in stream:
                size += len(line.encode("utf-8", errors="replace"))
                if size > _MAX_FRONTMATTER_BYTES:
                    return {}
                if line.rstrip("\r\n") == "---":
                    value = load_okf_yaml("".join(parts))
                    return value if isinstance(value, dict) else {}
                parts.append(line)
    except Exception:
        return {}
    return {}


def _timestamp_text(value: Any) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def latest_source_versions(wiki: str) -> dict[str, dict[str, Any]]:
    """Get the newest recorded last_modified value for each exact resource URI.

    The bounded wiki cache makes the hot path a cache lookup. A cache miss
    reads only concept frontmatter and is invalidated on normal wiki writes;
    its TTL also covers direct filesystem changes made outside the app.
    """
    from core.config import wiki_path
    from services.cache import get_cache

    root = wiki_path(wiki, create=False)
    key = f"source-freshness:{wiki}"
    cache = get_cache()
    cached = cache.get(key, root)
    if cached is not None:
        return cached

    with _INDEX_LOCK:
        cached = cache.get(key, root)
        if cached is not None:
            return cached

        from services.okf import _parse_timestamp
        from services.wiki import get_all_wiki_pages

        latest: dict[str, dict[str, Any]] = {}
        for page in get_all_wiki_pages(wiki):
            path = root / page.get("bundle_path", f"{page['slug']}.md")
            metadata = _read_source_metadata(path)
            records = metadata.get("sources")
            if isinstance(records, dict):
                records = [records]
            if not isinstance(records, list):
                continue
            for source in records:
                if not isinstance(source, dict):
                    continue
                resource = source.get("resource")
                if not isinstance(resource, str) or not resource.strip():
                    continue
                resource = resource.strip()
                raw_date = source.get("last_modified")
                parsed_date = _parse_timestamp(raw_date)
                if parsed_date is None:
                    continue
                if parsed_date.tzinfo is None:
                    from datetime import UTC
                    parsed_date = parsed_date.replace(tzinfo=UTC)
                current = latest.get(resource)
                record = {
                    "at": parsed_date,
                    "last_modified": _timestamp_text(raw_date),
                    "pages": [{"slug": page.get("slug", ""), "title": page.get("title", "")}],
                }
                if current is None or parsed_date > current["at"]:
                    latest[resource] = record
                elif parsed_date == current["at"]:
                    item = record["pages"][0]
                    if item not in current["pages"]:
                        current["pages"].append(item)

        cache.set(key, latest, root)
        return latest


def find_outdated_sources(
    wiki: str,
    slug: str,
    content: str,
    *,
    version_index: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """Return this concept's citations older than another recorded revision."""
    from services.okf import _parse_timestamp, load_okf_frontmatter

    try:
        metadata = load_okf_frontmatter(content).metadata
    except Exception:
        return []
    records = metadata.get("sources") if isinstance(metadata, dict) else None
    if isinstance(records, dict):
        records = [records]
    elif isinstance(records, str):
        records = [{"resource": records}]
    if not isinstance(records, list):
        return []

    if version_index is None:
        version_index = latest_source_versions(wiki)

    outdated: list[dict[str, str]] = []
    for source in records:
        if not isinstance(source, dict):
            continue
        resource = source.get("resource")
        cited_value = source.get("last_modified")
        cited_at = _parse_timestamp(cited_value)
        latest = version_index.get(resource) if isinstance(resource, str) else None
        if cited_at is None or latest is None or latest["at"] <= cited_at:
            continue
        latest_page = next(
            (page for page in latest["pages"] if page.get("slug") != slug),
            latest["pages"][0] if latest["pages"] else {"slug": "", "title": ""},
        )
        outdated.append({
            "source_id": str(source.get("id") or ""),
            "source_title": str(source.get("title") or resource),
            "resource": resource,
            "cited_last_modified": _timestamp_text(cited_value),
            "latest_last_modified": str(latest["last_modified"]),
            "latest_page_slug": str(latest_page.get("slug") or ""),
            "latest_page_title": str(latest_page.get("title") or ""),
        })
    return outdated
