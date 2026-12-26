# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Wiki-Analytik (Hubs, Sackgassen, Tags, Brücken).

Portiert aus llmWikiNG (get_wiki_analytics).
"""

from collections import Counter

from core.config import WIKI_DIR, wiki_path
from services.cache import get_cache
from services.tags import extract_tags
from services.wiki import get_all_wiki_pages, extract_links_from_content


_MAX_ANALYTICS_PAGE_BYTES = 512 * 1024


def get_wiki_analytics(wiki: str = "main") -> dict:
    root = wiki_path(wiki)
    cache = get_cache()
    cache_key = f"analytics:{wiki}"
    cached = cache.get(cache_key, root)
    if cached is not None:
        return cached

    wiki_pages = get_all_wiki_pages(wiki)

    inbound_links = {page["slug"]: 0 for page in wiki_pages}
    outbound_count = {page["slug"]: 0 for page in wiki_pages}
    outgoing_links: dict[str, list[str]] = {}
    tag_counts: dict[str, int] = {}
    slug_tags: dict[str, set] = {}
    tagged_pages = 0
    type_counts: Counter[str] = Counter()

    for page in wiki_pages:
        slug = page["slug"]
        slug_tags[slug] = set()
        type_counts[str(page.get("type") or "concept").lower()] += 1
        filepath = root / page.get("bundle_path", f"{slug}.md")
        if filepath.exists():
            try:
                with filepath.open("r", encoding="utf-8", errors="replace") as f:
                    content = f.read(_MAX_ANALYTICS_PAGE_BYTES)
                page_tags = extract_tags(content)
                slug_tags[slug] = set(page_tags)
                tagged_pages += bool(page_tags)
                for tag in page_tags:
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1

                links = [
                    target for target in extract_links_from_content(
                        content, page.get("bundle_path", f"{slug}.md"), bundle_root=root,
                    ) if target in inbound_links
                ]
                outgoing_links[slug] = links
                outbound_count[slug] = len(links)
                for target in links:
                    inbound_links[target] += 1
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

    bridges = []
    for page in wiki_pages:
        slug = page["slug"]
        seen_tags: set = set()
        for target in outgoing_links.get(slug, ()):
            seen_tags.update(slug_tags.get(target, ()))
        if len(seen_tags) > 1:
            bridges.append({
                "slug": slug,
                "title": page["title"],
                "tags_count": len(seen_tags),
                "connected_tags": sorted(seen_tags),
            })
    bridges.sort(key=lambda x: x["tags_count"], reverse=True)

    result = {
        "page_count": len(wiki_pages),
        "tagged_pages": tagged_pages,
        "tag_coverage": round(tagged_pages / len(wiki_pages) * 100, 1) if wiki_pages else 0.0,
        "unique_tags": len(tag_counts),
        "link_count": sum(outbound_count.values()),
        "linked_pages": sum(bool(inbound_links[slug] or outbound_count[slug]) for slug in inbound_links),
        "isolated_pages": sum(not inbound_links[slug] and not outbound_count[slug] for slug in inbound_links),
        "type_counts": sorted(type_counts.items(), key=lambda item: (-item[1], item[0])),
        "hubs": hubs[:8],
        "dead_ends": dead_ends[:8],
        "top_tags": top_tags,
        "bridges": bridges[:5],
    }
    cache.set(cache_key, result, root)
    return result


def get_mcp_usage_stats(wiki: str = "") -> dict:
    """Aggregiert MCP-Nutzungsstatistiken aus Audit-Logs, MCP-Keys und Usage-Tracking."""
    from services.quality import usage_summary

    recent_calls: list[dict] = []
    total_calls = 0
    top_tools: list[dict[str, object]] = []

    try:
        from services.audit import get_mcp_tool_usage_stats, get_recent_mcp_tool_logs
        total_calls, top_tools = get_mcp_tool_usage_stats()
        logs = get_recent_mcp_tool_logs(limit=10)
        for entry in logs:
            details = entry.get("details", "") or ""
            tool_name = entry.get("action", "mcp")
            marker = "MCP-Tool '"
            if marker in details:
                tool_name = details.split(marker, 1)[1].split("'", 1)[0] or tool_name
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
        "top_tools": top_tools,
        "top_tools_scope": "all_time",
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
