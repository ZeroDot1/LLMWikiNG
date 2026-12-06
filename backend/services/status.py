# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Short-lived snapshots for the expensive status dashboard."""

import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from services.analytics import get_magma_graph_stats, get_mcp_usage_stats, get_wiki_analytics
from services.lint import run_lint
from services.quality import usage_summary
from services.sync import is_sync_needed
from services.wiki import get_wiki_stats

_TTL_SECONDS = 30
_snapshots: dict[str, tuple[float, dict]] = {}
_HEALTH_CACHE_MAX = 512
_health_snapshots: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_health_locks = tuple(threading.Lock() for _ in range(32))
_lock = threading.RLock()
_aggregate_readiness_cache: tuple[float, tuple[str, ...], dict] | None = None
_aggregate_readiness_lock = threading.Lock()
_readiness_workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix="wiki-readiness")


def get_wiki_health_snapshot(wiki: str) -> dict:
    """Return a bounded summary for the API health endpoint, cached per wiki."""
    now = time.monotonic()
    with _lock:
        cached = _health_snapshots.get(wiki)
        if cached and now - cached[0] < _TTL_SECONDS:
            _health_snapshots.move_to_end(wiki)
            return dict(cached[1])
        wiki_lock = _health_locks[hash(wiki) % len(_health_locks)]

    with wiki_lock:
        now = time.monotonic()
        with _lock:
            cached = _health_snapshots.get(wiki)
            if cached and now - cached[0] < _TTL_SECONDS:
                _health_snapshots.move_to_end(wiki)
                return dict(cached[1])
        try:
            lint = run_lint(wiki, include_summary=True)
            sync_needed = is_sync_needed(wiki)
            okf_format_issue_count = sum(
                len(item.get("errors", [])) for item in lint.get("okf_format_issues", [])
            )
            result = {
                "page_count": int(lint.get("concept_count", 0)),
                "sync_needed": sync_needed,
                "okf_issues": len(lint.get("missing_type", [])) + okf_format_issue_count,
                "changed_sources": len(lint.get("changed_sources", [])),
                "broken_references": len(lint.get("missing", [])) + len(lint.get("broken_links", [])),
                "ready": not sync_needed and lint.get("issue_count", 0) == 0,
            }
        except Exception:
            result = {
                "page_count": 0,
                "sync_needed": True,
                "okf_issues": 1,
                "changed_sources": 0,
                "broken_references": 0,
                "ready": False,
            }
        with _lock:
            _health_snapshots.pop(wiki, None)
            _health_snapshots[wiki] = (now, result)
            while len(_health_snapshots) > _HEALTH_CACHE_MAX:
                _health_snapshots.popitem(last=False)
        return dict(result)


def get_wikis_health_snapshots(wikis: list[str]) -> dict[str, dict]:
    """Compute missing health snapshots concurrently with a bounded worker pool."""
    return {
        slug: snapshot
        for slug, snapshot in zip(
            wikis, _readiness_workers.map(get_wiki_health_snapshot, wikis)
        )
    }


def _readiness_for_wiki(wiki: str) -> dict:
    """Return the quality and sync state needed for readiness, without extra stats."""
    now = time.monotonic()
    with _lock:
        cached = _snapshots.get(wiki)
        if cached and now - cached[0] < _TTL_SECONDS:
            state = cached[1].get("readiness", {})
            return {
                "wiki": wiki,
                "ready": bool(state.get("ready", False)),
                "issues": int(state.get("issues", 0)),
                "changed_sources": int(state.get("changed_sources", 0)),
            }
    try:
        lint = run_lint(wiki)
        sync_needed = is_sync_needed(wiki)
        issues = int(lint.get("issue_count", 0))
        changed_sources = len(lint.get("changed_sources", []))
    except Exception:
        # A broken or inaccessible wiki must be reported as needing attention,
        # without preventing readiness results for the other wikis.
        return {"wiki": wiki, "ready": False, "issues": 1, "changed_sources": 0}
    return {
        "wiki": wiki,
        "ready": not sync_needed and issues == 0,
        "issues": issues,
        "changed_sources": changed_sources,
    }


def get_all_wikis_readiness(wikis: list[dict]) -> dict:
    """Aggregate readiness over every supplied wiki using a bounded worker pool."""
    global _aggregate_readiness_cache
    wiki_items = [(str(item.get("slug", "")), str(item.get("name") or item.get("slug", ""))) for item in wikis]
    wiki_items = [(slug, name) for slug, name in wiki_items if slug]
    cache_key = tuple(f"{slug}\0{name}" for slug, name in wiki_items)
    now = time.monotonic()
    cached = _aggregate_readiness_cache
    if cached and now - cached[0] < _TTL_SECONDS and cached[1] == cache_key:
        return cached[2]

    with _aggregate_readiness_lock:
        now = time.monotonic()
        cached = _aggregate_readiness_cache
        if cached and now - cached[0] < _TTL_SECONDS and cached[1] == cache_key:
            return cached[2]
        states = list(_readiness_workers.map(_readiness_for_wiki, (slug for slug, _ in wiki_items)))
        by_slug = {state["wiki"]: state for state in states}
        attention = [
            {"slug": slug, "name": name, **by_slug[slug]}
            for slug, name in wiki_items
            if not by_slug[slug]["ready"]
        ]
        result = {
            "ready": bool(states) and len(attention) == 0,
            "issues": sum(state["issues"] for state in states),
            "changed_sources": sum(state["changed_sources"] for state in states),
            "usage": usage_summary("all"),
            "wiki_count": len(states),
            "attention_wikis": attention,
        }
        _aggregate_readiness_cache = (now, cache_key, result)
        return result


def get_status_snapshot(wiki: str) -> dict:
    """Return one consistent, short-lived status snapshot per wiki."""
    now = time.monotonic()
    with _lock:
        cached = _snapshots.get(wiki)
        if cached and now - cached[0] < _TTL_SECONDS:
            return cached[1]

    lint = run_lint(wiki)
    try:
        sync_needed = is_sync_needed(wiki)
    except OSError:
        sync_needed = True
    snapshot = {
        "stats": get_wiki_stats(wiki),
        "analytics": get_wiki_analytics(wiki),
        "mcp_stats": get_mcp_usage_stats(wiki),
        "magma_stats": get_magma_graph_stats(wiki),
        "sync_needed": sync_needed,
        "readiness": {
            "ready": not sync_needed and lint.get("issue_count", 0) == 0,
            "issues": lint.get("issue_count", 0),
            "changed_sources": len(lint.get("changed_sources", [])),
            "usage": usage_summary(wiki),
        },
    }
    with _lock:
        _snapshots[wiki] = (now, snapshot)
    return snapshot


def invalidate_status_snapshot(wiki: str) -> None:
    """Drop a wiki snapshot after a mutation when immediate freshness matters."""
    global _aggregate_readiness_cache
    with _lock:
        _snapshots.pop(wiki, None)
        _health_snapshots.pop(wiki, None)
    with _aggregate_readiness_lock:
        _aggregate_readiness_cache = None
