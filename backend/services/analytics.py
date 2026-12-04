# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Wiki-Analytik (Hubs, Sackgassen, Tags, Brücken).

Portiert aus llmWikiNG (get_wiki_analytics).
"""

from __future__ import annotations

import re

from core.config import WIKI_DIR, wiki_path
from services.cache import get_cache
from services.wiki import get_all_wiki_pages, extract_links_from_content, SYSTEM_PAGES


def _parse_tags(line: str) -> list[str]:
    tags_line = line.split(":", 1)[1].strip()
    tags_line = tags_line.strip("[]").replace('"', '').replace("'", "")
    return [t.strip() for t in tags_line.split(",") if t.strip()]


def get_wiki_analytics(wiki: str = "main") -> dict:
    wiki_pages = get_all_wiki_pages(wiki)
    root = wiki_path(wiki)
    cache = get_cache()
    cache_key = f"analytics:{wiki}"
    cached = cache.get(cache_key, root)
    if cached is not None:
        return cached

    inbound_links = {page["slug"]: 0 for page in wiki_pages}
    outbound_count = {page["slug"]: 0 for page in wiki_pages}
    tag_counts: dict[str, int] = {}

    for page in wiki_pages:
        slug = page["slug"]
        filepath = root / f"{slug}.md"
        if filepath.exists():
            try:
                content = filepath.read_text(encoding="utf-8", errors="replace")
                fm_match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
                if fm_match:
                    for line in fm_match.group(1).split("\n"):
                        if line.startswith("tags:"):
                            for tag in _parse_tags(line):
                                tag_counts[tag] = tag_counts.get(tag, 0) + 1

                matches = extract_links_from_content(content)
                for t_slug in matches:
                    if t_slug in inbound_links:
                        inbound_links[t_slug] += 1
                        outbound_count[slug] += 1
            except OSError:
                continue

    hubs = []
    for page in wiki_pages:
        slug = page["slug"]
        count = inbound_links.get(slug, 0)
        if count > 0:
            hubs.append({"slug": slug, "title": page["title"], "links": count})
    hubs.sort(key=lambda x: x["links"], reverse=True)

    dead_ends = [page for page in wiki_pages if outbound_count.get(page["slug"], 0) == 0]
    top_tags = sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)[:8]

    # Brücken-Seiten: verlinkte Nachbarn mit größter Tag-Vielfalt
    slug_tags: dict[str, set] = {}
    for page in wiki_pages:
        slug = page["slug"]
        slug_tags[slug] = set()
        filepath = root / f"{slug}.md"
        if filepath.exists():
            try:
                content = filepath.read_text(encoding="utf-8", errors="replace")
                fm_match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
                if fm_match:
                    for line in fm_match.group(1).split("\n"):
                        if line.startswith("tags:"):
                            slug_tags[slug] = set(_parse_tags(line))
            except OSError:
                continue

    bridges = []
    for page in wiki_pages:
        slug = page["slug"]
        filepath = root / f"{slug}.md"
        if filepath.exists():
            try:
                content = filepath.read_text(encoding="utf-8", errors="replace")
                matches = extract_links_from_content(content)
                seen_tags: set = set()
                for t_slug in matches:
                    if t_slug in slug_tags:
                        seen_tags.update(slug_tags[t_slug])
                if len(seen_tags) > 1:
                    bridges.append({
                        "slug": slug,
                        "title": page["title"],
                        "tags_count": len(seen_tags),
                        "connected_tags": sorted(list(seen_tags)),
                    })
            except OSError:
                continue
    bridges.sort(key=lambda x: x["tags_count"], reverse=True)

    result = {
        "hubs": hubs[:8],
        "dead_ends": dead_ends[:8],
        "top_tags": top_tags,
        "bridges": bridges[:5],
    }
    cache.set(cache_key, result, root)
    return result


def get_mcp_usage_stats(wiki: str = "") -> dict:
    """Aggregiert MCP-Nutzungsstatistiken aus Audit-Logs, MCP-Keys und Usage-Tracking."""
    from collections import Counter
    import re
    from services.quality import usage_summary

    tool_counts: Counter[str] = Counter()
    recent_calls: list[dict] = []
    total_calls = 0

    try:
        from services.audit import get_logs
        logs, total = get_logs(limit=500, offset=0, category="mcp")
        total_calls = total
        for entry in logs:
            details = entry.get("details", "") or ""
            m = re.search(r"MCP-Tool '([^']+)'", details)
            tool_name = m.group(1) if m else entry.get("action", "mcp")
            tool_counts[tool_name] += 1
            if len(recent_calls) < 10:
                recent_calls.append({
                    "timestamp": entry.get("timestamp", ""),
                    "tool": tool_name,
                    "username": entry.get("username", "mcp-agent"),
                    "details": details[:120],
                })
    except Exception:
        pass

    keys_summary: list[dict] = []
    active_keys = 0
    total_keys = 0
    try:
        from core.storage import list_mcp_keys
        keys = list_mcp_keys()
        total_keys = len(keys)
        for k in keys:
            is_active = bool(k.get("active", True))
            if is_active:
                active_keys += 1
            keys_summary.append({
                "id": k.get("id", ""),
                "name": k.get("name", "?"),
                "active": is_active,
                "last_used": k.get("last_used") or "",
                "allowed_tools_count": len(k.get("allowed_tools") or []),
            })
    except Exception:
        pass

    usage = usage_summary(wiki)
    channels = usage.get("channels", {}) if isinstance(usage.get("channels"), dict) else {}
    return {
        "total_calls": total_calls,
        "top_tools": [{"tool": t, "count": c} for t, c in tool_counts.most_common(10)],
        "recent_calls": recent_calls,
        "active_keys": active_keys,
        "total_keys": total_keys,
        "keys": keys_summary,
        "mcp_reads": usage.get("mcp_reads", 0),
        "web_reads": channels.get("web", 0),
        "api_reads": channels.get("api", 0),
        "total_reads": usage.get("total_reads", 0),
        "channels": channels,
        "top_pages": usage.get("top_pages", []),
    }


def get_magma_graph_stats(wiki: str = "main") -> dict:
    """Liefert kompakte MAGMA Multi-Graph-Statistiken (4 orthogonale Sichten)."""
    try:
        from services.graph import build_multi_graph
        mg = build_multi_graph("__all__" if wiki in ("", "all", "__all__") else wiki)
        views = mg.get("views", {})
        return {
            "nodes": len(mg.get("nodes", [])),
            "total_edges": sum(len(v) for v in views.values()),
            "causal": len(views.get("causal", [])),
            "entity": len(views.get("entity", [])),
            "semantic": len(views.get("semantic", [])),
            "temporal": len(views.get("temporal", [])),
        }
    except Exception:
        return {"nodes": 0, "total_edges": 0, "causal": 0, "entity": 0, "semantic": 0, "temporal": 0}
