# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – central in-memory cache with explicit invalidation and TTL."""

from collections import OrderedDict
import threading
import time
from pathlib import Path
from typing import Any


class WikiCache:
    """Thread-safe cache whose hot path performs no filesystem traversal.

    Mutating services explicitly invalidate affected prefixes.  The TTL is a
    safety net for direct filesystem edits and separate processes.
    """

    def __init__(self, max_age_seconds: int = 300, max_entries: int = 2048) -> None:
        """Erstellt einen neuen Cache.

        Args:
            max_age_seconds: Maximum age of an entry as a direct-edit fallback.
            max_entries: Maximum number of cached entries before LRU eviction.
        """
        self._store: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.RLock()
        self._compute_locks = tuple(threading.Lock() for _ in range(257))
        self._max_age = max_age_seconds
        self._max_entries = max(1, max_entries)

    @staticmethod
    def _dir_mtime_ns(directory: Path | None) -> int | None:
        if directory is None:
            return None
        try:
            # ``exists()`` performs its own stat syscall.  A direct stat also
            # handles deleted paths via the same OSError path and halves the
            # metadata lookups on every cache hit.
            return directory.stat().st_mtime_ns
        except OSError:
            return None

    def get(self, key: str, directory: Path | None) -> Any | None:
        """Return an unexpired value belonging to the requested directory."""
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            if entry["directory"] != directory:
                return None
            if entry.get("mtime_ns") is not None:
                current_mtime = self._dir_mtime_ns(directory)
                if current_mtime != entry["mtime_ns"]:
                    del self._store[key]
                    return None
            if time.monotonic() - entry["ts"] > self._max_age:
                del self._store[key]
                return None
            self._store.move_to_end(key)
            return entry["value"]

    def set(self, key: str, value: Any, directory: Path | None) -> None:
        """Store a value; callers invalidate affected keys after mutations."""
        with self._lock:
            self._store[key] = {
                "value": value,
                "ts": time.monotonic(),
                "directory": directory,
                "mtime_ns": self._dir_mtime_ns(directory),
            }
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def get_or_compute(self, key: str, directory: Path | None, factory):
        """Coalesce concurrent cache misses for expensive per-wiki builders.

        Without this single-flight guard, a burst of page requests after a
        cache invalidation could each rescan and parse the entire wiki (or
        rebuild its graph) at once, saturating the shared worker pool.
        """
        cached = self.get(key, directory)
        if cached is not None:
            return cached
        compute_lock = self._compute_locks[hash(key) % len(self._compute_locks)]
        with compute_lock:
            cached = self.get(key, directory)
            if cached is not None:
                return cached
            value = factory()
            self.set(key, value, directory)
            return value

    def invalidate(self, key: str) -> None:
        """Löscht einen spezifischen Cache-Eintrag."""
        with self._lock:
            self._store.pop(key, None)

    def invalidate_prefix(self, prefix: str) -> None:
        """Löscht alle Einträge mit dem gegebenen Key-Präfix."""
        with self._lock:
            keys = [k for k in self._store if k.startswith(prefix)]
            for k in keys:
                del self._store[k]

    def clear(self) -> None:
        """Löscht den gesamten Cache."""
        with self._lock:
            self._store.clear()

    def stats(self) -> dict:
        """Gibt Cache-Statistiken zurück."""
        with self._lock:
            return {
                "entries": len(self._store),
                "keys": list(self._store.keys()),
            }


_cache = WikiCache(max_age_seconds=300)


def get_cache() -> WikiCache:
    """Gibt die globale Cache-Instanz zurück."""
    return _cache


def invalidate_wiki_cache(wiki: str) -> None:
    """Invalidate derived data immediately after a wiki mutation."""
    from services.wiki import invalidate_wiki_storage_stats

    invalidate_wiki_storage_stats(wiki)
    for namespace in ("pages", "graph", "multi-graph", "tags", "analytics", "source-freshness"):
        _cache.invalidate(f"{namespace}:{wiki}")
    _cache.invalidate("graph:__all__")
    _cache.invalidate("multi-graph:__all__")
    try:
        from services.tags import invalidate_tag_store
        invalidate_tag_store(wiki)
    except Exception:
        pass
    from services.status import invalidate_status_snapshot

    invalidate_status_snapshot(wiki)
    invalidate_status_snapshot("all")
    invalidate_status_snapshot("__all__")
    try:
        from web import invalidate_sync_badge

        invalidate_sync_badge(wiki)
    except Exception:
        pass
