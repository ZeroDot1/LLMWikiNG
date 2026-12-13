# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Projekt Matrix: paralleler FTS5-Reader über alle Shards.

Der Searcher öffnet jeden vorhandenen Shard kurzzeitig, führt eine BM25-
Abfrage aus und aggregiert die Ergebnisse. Die Anzahl gleichzeitiger
Verbindungen ist über ein prozessweit geteiltes Slot-Limit begrenzt.
"""

from collections import OrderedDict
from collections import deque
import asyncio
from contextlib import asynccontextmanager, closing
import logging
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path


from core.config import (
    BASE_PATH,
    MATRIX_DATA_ROOT,
    MATRIX_MAX_CONCURRENT_READS,
    MATRIX_SHARDS,
    slugify_wiki,
)
from services.async_utils import run_blocking

log = logging.getLogger("llmwiking.matrix.searcher")

# Pro-Shard-Limit: nur die besten Treffer je Shard holen und global sortieren.
_PER_SHARD_LIMIT = 10
_QUERY_TIMEOUT = 10.0
_SHARD_PATH_CACHE: OrderedDict[tuple[Path, str], tuple[float, int, tuple[Path, ...]]] = OrderedDict()
_SHARD_PATH_CACHE_MAX = 512
_SHARD_PATH_CACHE_MAX_BYTES = 4 * 1024 * 1024
_SHARD_PATH_CACHE_LOCK = threading.Lock()
_SEARCH_CACHE: OrderedDict[tuple, tuple[float, float, int, dict]] = OrderedDict()
_SEARCH_CACHE_TTL = 7.0
_SEARCH_CACHE_MAX = 512
_SEARCH_CACHE_MAX_BYTES = 16 * 1024 * 1024
_SEARCH_CACHE_LOCK = threading.Lock()
_SEARCH_CACHE_BYTES = 0
_RAM_CACHE_DEFAULT_TTL_SECONDS = 18000
_RAM_CACHE_MAX_TTL_SECONDS = 86400


def _configured_ram_cache_ttl_seconds() -> int:
    try:
        from core.config import load_app_config
        value = int(load_app_config().get("ram_cache_ttl_seconds", _RAM_CACHE_DEFAULT_TTL_SECONDS))
        return max(0, min(_RAM_CACHE_MAX_TTL_SECONDS, value))
    except (TypeError, ValueError, OSError):
        return _RAM_CACHE_DEFAULT_TTL_SECONDS


def _deep_size(value, seen: set[int] | None = None) -> int:
    """Approximate retained Python payload size for the JSON-shaped cache values."""
    if seen is None:
        seen = set()
    identity = id(value)
    if identity in seen:
        return 0
    seen.add(identity)
    size = sys.getsizeof(value)
    if isinstance(value, dict):
        size += sum(_deep_size(key, seen) + _deep_size(item, seen) for key, item in value.items())
    elif isinstance(value, (list, tuple, set, frozenset)):
        size += sum(_deep_size(item, seen) for item in value)
    return size


def get_ram_cache_stats() -> dict[str, int]:
    """Return bounded, approximate Matrix cache occupancy without scanning shards."""
    with _SEARCH_CACHE_LOCK:
        search_entries = len(_SEARCH_CACHE)
        search_bytes = _SEARCH_CACHE_BYTES
    with _SHARD_PATH_CACHE_LOCK:
        path_entries = len(_SHARD_PATH_CACHE)
        path_bytes = sum(_deep_size(paths) for _, _, paths in _SHARD_PATH_CACHE.values())
    from services.matrix_bloom import cache_stats as bloom_cache_stats
    bloom = bloom_cache_stats()
    return {
        "ttl_seconds": _configured_ram_cache_ttl_seconds(),
        "search_cache_entries": search_entries,
        "search_cache_estimated_bytes": search_bytes,
        "shard_path_cache_entries": path_entries,
        "shard_path_cache_estimated_bytes": path_bytes,
        "estimated_bytes": search_bytes + path_bytes + bloom["bloom_estimated_bytes"],
        "read_connections": 0,
        "bloom_entries": bloom["bloom_entries"],
        "bloom_estimated_bytes": bloom["bloom_estimated_bytes"],
        "bitmap_entries": 0,
    }


def clear_ram_caches() -> dict[str, int]:
    """Clear all Matrix in-memory caches and report the released estimate."""
    global _SEARCH_CACHE_BYTES
    with _SEARCH_CACHE_LOCK:
        search_entries = len(_SEARCH_CACHE)
        search_bytes = _SEARCH_CACHE_BYTES
        _SEARCH_CACHE.clear()
        _SEARCH_CACHE_BYTES = 0
    with _SHARD_PATH_CACHE_LOCK:
        path_entries = len(_SHARD_PATH_CACHE)
        path_bytes = sum(_deep_size(paths) for _, _, paths in _SHARD_PATH_CACHE.values())
        _SHARD_PATH_CACHE.clear()
    from services.matrix_bloom import clear_cache as clear_bloom_cache
    bloom_entries, bloom_bytes = clear_bloom_cache()
    import gc
    collected = gc.collect()
    return {
        "entries_removed": search_entries + path_entries + bloom_entries,
        "estimated_bytes_freed": search_bytes + path_bytes + bloom_bytes,
        "objects_collected": collected,
    }


def evict_expired_caches(now: float | None = None) -> dict[str, int]:
    """Evict idle Matrix cache entries; result freshness remains capped at 7 seconds."""
    global _SEARCH_CACHE_BYTES
    now = time.monotonic() if now is None else now
    ttl = _configured_ram_cache_ttl_seconds()
    removed_search = removed_paths = 0
    with _SEARCH_CACHE_LOCK:
        for key, (last_used, created, size, _response) in list(_SEARCH_CACHE.items()):
            if ttl == 0 or now - last_used >= ttl or now - created >= _SEARCH_CACHE_TTL:
                _SEARCH_CACHE.pop(key, None)
                _SEARCH_CACHE_BYTES = max(0, _SEARCH_CACHE_BYTES - size)
                removed_search += 1
    with _SHARD_PATH_CACHE_LOCK:
        for key, (last_used, _directory_mtime, _paths) in list(_SHARD_PATH_CACHE.items()):
            if ttl == 0 or now - last_used >= ttl:
                _SHARD_PATH_CACHE.pop(key, None)
                removed_paths += 1
    from services.matrix_bloom import evict_expired as evict_bloom_cache
    removed_bloom = evict_bloom_cache(ttl, now)
    removed = removed_search + removed_paths + removed_bloom
    if removed:
        import gc
        gc.collect()
    return {
        "search_entries_removed": removed_search,
        "path_entries_removed": removed_paths,
        "bloom_entries_removed": removed_bloom,
    }


def invalidate_search_cache(wiki: str | None = None) -> None:
    """Invalidate short lived result and shard caches after an index update."""
    global _SEARCH_CACHE_BYTES
    with _SEARCH_CACHE_LOCK:
        if wiki is None:
            _SEARCH_CACHE.clear()
            _SEARCH_CACHE_BYTES = 0
        else:
            slug = slugify_wiki(wiki)
            for key in list(_SEARCH_CACHE):
                if slug in key[1]:
                    removed = _SEARCH_CACHE.pop(key, None)
                    if removed:
                        _SEARCH_CACHE_BYTES = max(0, _SEARCH_CACHE_BYTES - removed[2])
    with _SHARD_PATH_CACHE_LOCK:
        if wiki is None:
            _SHARD_PATH_CACHE.clear()
        else:
            slug = slugify_wiki(wiki)
            for key in list(_SHARD_PATH_CACHE):
                if key[1] == slug:
                    _SHARD_PATH_CACHE.pop(key, None)


def _read_connection(shard_path: Path) -> sqlite3.Connection:
    """Open a short-lived read-only connection for one shard query.

    AnyIO worker threads are reused across requests and may differ between
    searches. Thread-local connection caches therefore accumulate open SQLite
    handles across many workers and shards, eventually exhausting the process
    file-descriptor limit. The caller must close the returned connection.
    """
    uri = shard_path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=_QUERY_TIMEOUT)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA mmap_size=268435456")
    except BaseException:
        conn.close()
        raise
    return conn
class _CrossLoopAsyncSlots:
    """Fair process-wide async capacity limiter shared by independent loops."""

    def __init__(self, capacity: int) -> None:
        self.capacity = max(1, capacity)
        self._lock = threading.Lock()
        self._active = 0
        self._waiters: deque[dict] = deque()

    async def acquire(self) -> None:
        loop = asyncio.get_running_loop()
        with self._lock:
            if self._active < self.capacity and not self._waiters:
                self._active += 1
                return
            waiter = {"loop": loop, "future": loop.create_future(), "state": "queued"}
            self._waiters.append(waiter)
        try:
            await waiter["future"]
        except BaseException:
            release_slot = False
            with self._lock:
                state = waiter["state"]
                if state == "queued":
                    waiter["state"] = "cancelled"
                    try:
                        self._waiters.remove(waiter)
                    except ValueError:
                        pass
                elif state in {"granted", "claimed"}:
                    waiter["state"] = "cancelled"
                    release_slot = True
            if release_slot:
                self._release_slot()
            raise
        with self._lock:
            if waiter["state"] == "claimed":
                waiter["state"] = "active"

    def release(self) -> None:
        self._release_slot()

    def _release_slot(self) -> None:
        waiter = None
        with self._lock:
            while self._waiters:
                candidate = self._waiters.popleft()
                if candidate["state"] != "queued":
                    continue
                candidate["state"] = "granted"
                waiter = candidate
                break
            if waiter is None:
                self._active = max(0, self._active - 1)
                return
        try:
            waiter["loop"].call_soon_threadsafe(self._wake_waiter, waiter)
        except RuntimeError:
            # A caller may close an auxiliary loop during shutdown. Pass its
            # reserved slot on rather than leaking capacity permanently.
            with self._lock:
                if waiter["state"] == "granted":
                    waiter["state"] = "cancelled"
                    release_slot = True
                else:
                    release_slot = False
            if release_slot:
                self._release_slot()

    def _wake_waiter(self, waiter: dict) -> None:
        release_slot = False
        with self._lock:
            if waiter["state"] != "granted":
                return
            future = waiter["future"]
            if future.cancelled() or future.done():
                waiter["state"] = "cancelled"
                release_slot = True
            else:
                waiter["state"] = "claimed"
                future.set_result(None)
        if release_slot:
            self._release_slot()


_GLOBAL_QUERY_SLOTS = _CrossLoopAsyncSlots(MATRIX_MAX_CONCURRENT_READS)


@asynccontextmanager
async def _global_query_semaphore():
    """Share one SQLite fan-out budget without parking threads for waiters."""
    await _GLOBAL_QUERY_SLOTS.acquire()
    try:
        yield
    finally:
        _GLOBAL_QUERY_SLOTS.release()

_QUERY_SQL = """
SELECT
    d.wiki_id    AS wiki_id,
    d.doc_id     AS doc_id,
    d.title      AS title,
    d.tags       AS tags,
    d.md_path    AS md_path,
    d.doc_type   AS doc_type,
    d.updated_at AS updated_at,
    snippet(fts, 1, '<mark>', '</mark>', '...', 32) AS snippet,
    bm25(fts)    AS rank
FROM fts
JOIN docs d ON d.rowid = fts.rowid
WHERE fts MATCH ?
ORDER BY rank
LIMIT ?
"""


def _read_shard_rows(shard_path: Path, sql: str, parameters: tuple) -> list[dict]:
    """Run one bounded, synchronous SQLite read in the shared worker pool."""
    with closing(_read_connection(shard_path)) as conn:
        return [dict(row) for row in conn.execute(sql, parameters).fetchall()]


def _fts_query_terms(query: str) -> set[str]:
    """Use FTS' porter/unicode tokenizer for recall-safe shard Bloom checks."""
    from services.matrix_bloom import tokenize_fts
    return tokenize_fts(query)


def _build_query_plan(
    query: str, tag_filters: list[str], wikis: list[str], limit: int
) -> tuple[str, tuple] | None:
    """Build the invariant FTS SQL once per search, not once per shard."""
    words = re.findall(r"\w+", query)
    if not words or not wikis:
        return None
    fts_query = " OR ".join(f'"{word}"' for word in words)
    filters = ["d.wiki_id IN (" + ",".join("?" for _ in wikis) + ")"]
    parameters: list[object] = [fts_query, *wikis]
    for tag in tag_filters:
        filters.append("instr(',' || d.tags || ',', ?) > 0")
        parameters.append(f",{tag},")
    parameters.append(limit)
    sql = _QUERY_SQL.replace(
        "WHERE fts MATCH ?", "WHERE fts MATCH ? AND " + " AND ".join(filters)
    )
    return sql, tuple(parameters)


class MatrixSearcher:
    """Durchsucht die Matrix-Shards mit parallelen FTS5-Queries."""

    def __init__(
        self,
        data_root: str | Path | None = None,
        max_concurrent: int | None = None,
    ) -> None:
        self.data_root = Path(data_root or MATRIX_DATA_ROOT)
        self.shards = MATRIX_SHARDS
        configured_limit = max_concurrent or MATRIX_MAX_CONCURRENT_READS
        self.max_concurrent = max(1, min(configured_limit, MATRIX_MAX_CONCURRENT_READS))
        self._sem = asyncio.Semaphore(self.max_concurrent)

    async def search(
        self,
        wiki_ids: list[str],
        query: str,
        limit: int = 30,
        tags: list[str] | None = None,
    ) -> dict:
        """Sucht über alle Shards und liefert sortierte Ergebnisse.

        Returns:
            Dict mit den Schlüsseln ``results``, ``total``, ``search_time_ms``
            und ``shards_queried``.
        """
        global _SEARCH_CACHE_BYTES
        if limit < 1:
            raise ValueError("Search limit must be positive")
        start = time.perf_counter()
        # Tag-Filter normalisieren, damit Groß-/Kleinschreibung und
        # Umlaute korrekt mit den indizierten (normalisierten) Tags matchen.
        try:
            from services.tags import normalize_tag
            tag_filters = [normalize_tag(t) for t in (tags or []) if t]
        except ImportError, Exception:
            tag_filters = [t.lower() for t in (tags or []) if t]
        # Wiki metadata and shard discovery involve filesystem walks; keep
        # them off the event loop just like the SQLite queries themselves.
        wikis, cache_ttl, data_root = await asyncio.gather(
            run_blocking(self._resolve_wikis, wiki_ids),
            run_blocking(_configured_ram_cache_ttl_seconds),
            run_blocking(self.data_root.resolve),
        )
        query_text = query.strip()
        cache_key = (str(data_root), tuple(sorted(wikis)), query_text.casefold(), limit, tuple(tag_filters))
        now = time.monotonic()
        cached_response = None
        if cache_ttl > 0:
            with _SEARCH_CACHE_LOCK:
                cached = _SEARCH_CACHE.get(cache_key)
                if cached and now - cached[1] < min(_SEARCH_CACHE_TTL, cache_ttl):
                    _SEARCH_CACHE[cache_key] = (now, cached[1], cached[2], cached[3])
                    _SEARCH_CACHE.move_to_end(cache_key)
                    cached_response = cached[3]
                elif cached:
                    removed = _SEARCH_CACHE.pop(cache_key)
                    _SEARCH_CACHE_BYTES = max(0, _SEARCH_CACHE_BYTES - removed[2])
        if cached_response is not None:
            return {
                **cached_response,
                "results": [dict(row) for row in cached_response["results"]],
                "search_time_ms": int((time.perf_counter() - start) * 1000),
            }

        query_plan = await run_blocking(_build_query_plan, query_text, tag_filters, wikis, limit)
        if query_plan is None:
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return {
                "results": [], "total": 0, "search_time_ms": elapsed_ms,
                "shards_queried": 0, "shards_available": 0, "shards_failed": 0,
            }

        shard_paths = await run_blocking(self._shard_paths, wikis, cache_ttl)
        shards_available = len(shard_paths)
        query_terms = await run_blocking(_fts_query_terms, query_text)
        if shard_paths:
            from services.matrix_bloom import prune_shards
            shard_paths, shards_pruned = await run_blocking(
                prune_shards, shard_paths, query_terms, tag_filters, cache_ttl
            )
        else:
            shards_pruned = 0
        shards_queried = 0
        shards_failed = 0
        results: list[dict] = []
        shard_iterator = iter(shard_paths)

        async def worker() -> None:
            nonlocal shards_queried, shards_failed
            while True:
                shard_path = next(shard_iterator, None)
                if shard_path is None:
                    return
                try:
                    outcome = await self._query_shard(
                        shard_path,
                        query_text,
                        tag_filters,
                        wikis,
                        limit,
                        query_plan=query_plan,
                    )
                except Exception as exc:
                    shards_failed += 1
                    log.warning("MatrixSearcher: Shard-Fehler übersprungen: %s", exc)
                    continue
                if outcome is not None:
                    shards_queried += 1
                    results.extend(outcome)

        workers = [
            asyncio.create_task(worker())
            for _ in range(min(self.max_concurrent, len(shard_paths)))
        ]
        try:
            await asyncio.gather(*workers)
        except BaseException:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            raise

        results.sort(key=lambda r: r.get("score", 0), reverse=True)
        results = results[:limit]
        elapsed_ms = int((time.perf_counter() - start) * 1000)

        response = {
            "results": results,
            "total": len(results),
            "search_time_ms": elapsed_ms,
            "shards_queried": shards_queried,
            "shards_available": shards_available,
            "shards_pruned": shards_pruned,
            "shards_failed": shards_failed,
        }
        if cache_ttl > 0:
            cache_size = _deep_size(response)
            if cache_size <= _SEARCH_CACHE_MAX_BYTES:
                with _SEARCH_CACHE_LOCK:
                    previous = _SEARCH_CACHE.pop(cache_key, None)
                    if previous:
                        _SEARCH_CACHE_BYTES = max(0, _SEARCH_CACHE_BYTES - previous[2])
                    _SEARCH_CACHE[cache_key] = (time.monotonic(), time.monotonic(), cache_size, response)
                    _SEARCH_CACHE_BYTES += cache_size
                    while len(_SEARCH_CACHE) > _SEARCH_CACHE_MAX or _SEARCH_CACHE_BYTES > _SEARCH_CACHE_MAX_BYTES:
                        _, removed = _SEARCH_CACHE.popitem(last=False)
                        _SEARCH_CACHE_BYTES = max(0, _SEARCH_CACHE_BYTES - removed[2])
        return response

    def _shard_paths(
        self, wikis: list[str] | None = None, cache_ttl: int | None = None
    ) -> list[Path]:
        """Return only requested wiki shards, without walking the global catalog."""
        if wikis is None:
            try:
                return sorted(self.data_root.glob("*_shard_*.db"))
            except OSError:
                return []
        try:
            directory_mtime = self.data_root.stat().st_mtime_ns
        except OSError:
            return []
        requested = sorted({slugify_wiki(wiki) for wiki in wikis if wiki})
        if cache_ttl is None:
            cache_ttl = _configured_ram_cache_ttl_seconds()
        paths: list[Path] = []
        for wiki in requested:
            cache_key = (self.data_root, wiki)
            if cache_ttl > 0:
                with _SHARD_PATH_CACHE_LOCK:
                    cached = _SHARD_PATH_CACHE.get(cache_key)
                    if cached and cached[1] == directory_mtime and time.monotonic() - cached[0] < cache_ttl:
                        _SHARD_PATH_CACHE[cache_key] = (time.monotonic(), cached[1], cached[2])
                        _SHARD_PATH_CACHE.move_to_end(cache_key)
                        paths.extend(cached[2])
                        continue
                    if cached:
                        _SHARD_PATH_CACHE.pop(cache_key, None)

            wiki_paths = tuple(
                shard_path
                for shard_number in range(self.shards)
                if (shard_path := self.data_root / f"{wiki}_shard_{shard_number:03d}.db").is_file()
            )
            if cache_ttl > 0:
                with _SHARD_PATH_CACHE_LOCK:
                    _SHARD_PATH_CACHE[cache_key] = (time.monotonic(), directory_mtime, wiki_paths)
                    _SHARD_PATH_CACHE.move_to_end(cache_key)
                    while (
                        len(_SHARD_PATH_CACHE) > _SHARD_PATH_CACHE_MAX
                        or sum(_deep_size(value[2]) for value in _SHARD_PATH_CACHE.values())
                        > _SHARD_PATH_CACHE_MAX_BYTES
                    ):
                        _SHARD_PATH_CACHE.popitem(last=False)
            paths.extend(wiki_paths)
        return paths

    def _resolve_wikis(self, wiki_ids: list[str]) -> list[str]:
        from core.config import list_wikis

        wanted = set(wiki_ids or [])
        if not wanted or "all" in wanted:
            return [w.get("slug") or w.get("name") for w in list_wikis()]
        return list(wanted)

    async def _query_shard(
        self,
        shard_path: Path,
        query: str,
        tag_filters: list[str],
        wikis: list[str],
        limit: int = _PER_SHARD_LIMIT,
        *,
        query_plan: tuple[str, tuple] | None = None,
    ) -> list[dict] | None:
        async with self._sem, _global_query_semaphore():
            if query_plan is None:
                query_plan = await run_blocking(_build_query_plan, query, tag_filters, wikis, limit)
            if query_plan is None:
                return []
            sql, parameters = query_plan
            rows = await run_blocking(_read_shard_rows, shard_path, sql, parameters)

        out: list[dict] = []
        for row in rows:
            wiki_id = row["wiki_id"]
            if wikis and wiki_id not in wikis:
                continue
            row_tags = [t.strip() for t in (row["tags"] or "").split(",") if t.strip()]
            if tag_filters and not all(t in row_tags for t in tag_filters):
                continue
            md_path = row["md_path"] or row["doc_id"]
            slug = md_path[:-3] if md_path.endswith(".md") else md_path
            out.append(
                {
                    "doc_id": row["doc_id"],
                    "wiki": wiki_id,
                    "title": row["title"],
                    "slug": slug,
                    "path": f"wikis/{wiki_id}/{md_path}",
                    "url": f"{BASE_PATH}/wiki/{wiki_id}/{slug}",
                    "snippet": row["snippet"],
                    "tags": row_tags,
                    "doc_type": row["doc_type"],
                    "updated_at": row["updated_at"],
                    "timestamp": row["updated_at"],
                    "score": abs(row["rank"]),
                }
            )
        return out

    def get_stats(self) -> dict:
        """Liefert Groesse und Anzahl der Shards sowie das Concurrent-Limit."""
        shard_count = 0
        total_size = 0
        try:
            for f in self.data_root.glob("*_shard_*.db"):
                shard_count += 1
                try:
                    total_size += f.stat().st_size
                except OSError:
                    pass
        except OSError as exc:
            log.warning("Could not inspect Matrix shards: %s", exc)
        return {
            "shard_count": shard_count,
            "total_size_bytes": total_size,
            "total_size_mb": round(total_size / (1024 * 1024), 2),
            "max_concurrent": self.max_concurrent,
        }
