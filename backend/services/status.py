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
_aggregate_readiness_worker_lock = threading.Lock()
_aggregate_readiness_refreshing = False
_aggregate_readiness_generation = 0
_aggregate_readiness_cache_generation = -1
_aggregate_readiness_refresh_error = False
_status_snapshot_generations: dict[str, int] = {}
_status_snapshot_refreshing: set[str] = set()
_status_snapshot_refresh_errors: set[str] = set()
_readiness_workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix="wiki-readiness")
_aggregate_readiness_workers = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wiki-readiness-refresh")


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


def _compute_all_wikis_readiness(wiki_items: list[tuple[str, str]]) -> dict:
    """Compute full readiness serially to avoid competing filesystem scans."""
    states = [_readiness_for_wiki(slug) for slug, _ in wiki_items]
    by_slug = {state["wiki"]: state for state in states}
    attention = [
        {"slug": slug, "name": name, **by_slug[slug]}
        for slug, name in wiki_items
        if not by_slug[slug]["ready"]
    ]
    return {
        "ready": bool(states) and len(attention) == 0,
        "issues": sum(state["issues"] for state in states),
        "changed_sources": sum(state["changed_sources"] for state in states),
        "usage": usage_summary("all"),
        "wiki_count": len(states),
        "attention_wikis": attention,
        "_computed_at": time.monotonic(),
    }


def _empty_usage_summary() -> dict:
    """Keep the complete usage shape without reading its file in the request."""
    return {"pages_tracked": 0, "total_reads": 0, "mcp_reads": 0, "channels": {}, "top_pages": []}


def _refresh_all_wikis_readiness(wiki_items: list[tuple[str, str]], cache_key: tuple[str, ...], generation: int) -> None:
    global _aggregate_readiness_cache, _aggregate_readiness_cache_generation, _aggregate_readiness_refreshing, _aggregate_readiness_refresh_error
    try:
        result = _compute_all_wikis_readiness(wiki_items)
        with _aggregate_readiness_lock:
            if generation == _aggregate_readiness_generation:
                _aggregate_readiness_cache = (result.pop("_computed_at"), cache_key, result)
                _aggregate_readiness_cache_generation = generation
                _aggregate_readiness_refresh_error = False
    except Exception:
        # Keep the last complete snapshot available if a refresh fails.
        import logging
        logging.getLogger("llmwiking.status").exception("All-wiki readiness refresh failed")
        with _aggregate_readiness_lock:
            _aggregate_readiness_refresh_error = True
    finally:
        with _aggregate_readiness_worker_lock:
            _aggregate_readiness_refreshing = False


def get_all_wikis_readiness(wikis: list[dict]) -> dict:
    """Return the last full readiness result immediately; refresh it in background."""
    global _aggregate_readiness_refreshing
    wiki_items = [(str(item.get("slug", "")), str(item.get("name") or item.get("slug", ""))) for item in wikis]
    wiki_items = [(slug, name) for slug, name in wiki_items if slug]
    cache_key = tuple(f"{slug}\0{name}" for slug, name in wiki_items)
    with _aggregate_readiness_lock:
        cached = _aggregate_readiness_cache
        generation = _aggregate_readiness_generation
        cache_generation = _aggregate_readiness_cache_generation
        refresh_error = _aggregate_readiness_refresh_error
    fresh = bool(
        cached
        and time.monotonic() - cached[0] < _TTL_SECONDS
        and cached[1] == cache_key
        and cache_generation == generation
    )
    with _aggregate_readiness_worker_lock:
        if not fresh and not _aggregate_readiness_refreshing:
            _aggregate_readiness_refreshing = True
            try:
                _aggregate_readiness_workers.submit(_refresh_all_wikis_readiness, wiki_items, cache_key, generation)
            except RuntimeError:
                _aggregate_readiness_refreshing = False
        refreshing = _aggregate_readiness_refreshing
    if cached and cached[1] == cache_key:
        result = dict(cached[2])
        result.update(refreshing=refreshing, last_checked=cached[0], refresh_error=refresh_error)
        return result
    return {
        "ready": False,
        "issues": 0,
        "changed_sources": 0,
        "usage": _empty_usage_summary(),
        "wiki_count": len(wiki_items),
        "attention_wikis": [],
        "refreshing": refreshing,
        "last_checked": None,
        "refresh_error": refresh_error,
    }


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


def _build_status_snapshot(wiki: str) -> dict:
    """Compute the full selected-wiki dashboard snapshot in a worker."""
    lint = run_lint(wiki)
    try:
        sync_needed = is_sync_needed(wiki)
    except OSError:
        sync_needed = True
    return {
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


def _refresh_status_snapshot(wiki: str, generation: int) -> None:
    try:
        snapshot = _build_status_snapshot(wiki)
        with _lock:
            if generation == _status_snapshot_generations.get(wiki, 0):
                _snapshots[wiki] = (time.monotonic(), snapshot)
                _status_snapshot_refresh_errors.discard(wiki)
    except Exception:
        import logging
        logging.getLogger("llmwiking.status").exception("Status snapshot refresh failed for wiki %s", wiki)
        with _lock:
            _status_snapshot_refresh_errors.add(wiki)
    finally:
        with _lock:
            _status_snapshot_refreshing.discard(wiki)


def get_status_snapshot_for_ui(wiki: str) -> dict:
    """Serve the last complete status snapshot and refresh stale data off-request."""
    now = time.monotonic()
    with _lock:
        cached = _snapshots.get(wiki)
        generation = _status_snapshot_generations.get(wiki, 0)
        fresh = bool(cached and now - cached[0] < _TTL_SECONDS)
        if not fresh and wiki not in _status_snapshot_refreshing:
            _status_snapshot_refreshing.add(wiki)
            _status_snapshot_refresh_errors.discard(wiki)
            try:
                _aggregate_readiness_workers.submit(_refresh_status_snapshot, wiki, generation)
            except RuntimeError:
                _status_snapshot_refreshing.discard(wiki)
                _status_snapshot_refresh_errors.add(wiki)
        refreshing = wiki in _status_snapshot_refreshing
        refresh_error = wiki in _status_snapshot_refresh_errors
    if cached:
        result = dict(cached[1])
        result.update(snapshot_refreshing=refreshing, snapshot_last_checked=cached[0], snapshot_refresh_error=refresh_error)
        return result
    return {
        "stats": {"page_count": 0, "word_count": 0, "raw_count": 0, "export_count": 0},
        "analytics": {"page_count": 0, "tag_coverage": 0, "unique_tags": 0, "link_count": 0, "isolated_pages": 0, "type_counts": [], "top_tags": [], "hubs": [], "bridges": [], "dead_ends": []},
        "mcp_stats": {"total_calls": 0, "top_tools": [], "top_pages": [], "active_keys": 0, "total_keys": 0, "mcp_reads": 0, "web_reads": 0, "api_reads": 0},
        "magma_stats": {"nodes": 0, "causal": 0, "entity": 0, "semantic": 0, "temporal": 0},
        "sync_needed": False,
        "readiness": {"ready": False, "issues": 0, "changed_sources": 0, "usage": {}},
        "snapshot_refreshing": refreshing,
        "snapshot_last_checked": None,
        "snapshot_refresh_error": refresh_error,
    }


def invalidate_status_snapshot(wiki: str) -> None:
    """Drop a wiki snapshot after a mutation when immediate freshness matters."""
    global _aggregate_readiness_generation
    with _lock:
        if wiki in _snapshots:
            _, snapshot = _snapshots[wiki]
            _snapshots[wiki] = (time.monotonic() - _TTL_SECONDS - 1, snapshot)
        _status_snapshot_generations[wiki] = _status_snapshot_generations.get(wiki, 0) + 1
        _health_snapshots.pop(wiki, None)
    with _aggregate_readiness_lock:
        _aggregate_readiness_generation += 1
