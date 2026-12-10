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
from contextlib import asynccontextmanager
import logging
import re
import sqlite3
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
_SHARD_PATH_CACHE: OrderedDict[tuple[Path, str], tuple[int, tuple[Path, ...]]] = OrderedDict()
_SHARD_PATH_CACHE_MAX = 512
_SHARD_PATH_CACHE_LOCK = threading.Lock()
_READ_CONNECTIONS = threading.local()
_READ_CONNECTION_CACHE_MAX = 16
_SEARCH_CACHE: OrderedDict[tuple, tuple[float, dict]] = OrderedDict()
_SEARCH_CACHE_TTL = 7.0
_SEARCH_CACHE_MAX = 512
_SEARCH_CACHE_LOCK = threading.Lock()


def invalidate_search_cache(wiki: str | None = None) -> None:
    """Invalidate short lived result and shard caches after an index update."""
    with _SEARCH_CACHE_LOCK:
        if wiki is None:
            _SEARCH_CACHE.clear()
        else:
            slug = slugify_wiki(wiki)
            for key in list(_SEARCH_CACHE):
                if slug in key[1]:
                    _SEARCH_CACHE.pop(key, None)
    with _SHARD_PATH_CACHE_LOCK:
        if wiki is None:
            _SHARD_PATH_CACHE.clear()
        else:
            slug = slugify_wiki(wiki)
            for key in list(_SHARD_PATH_CACHE):
                if key[1] == slug:
                    _SHARD_PATH_CACHE.pop(key, None)


def _read_connection(shard_path: Path) -> sqlite3.Connection:
    """Reuse a thread-owned, read-only connection with bounded per-thread state."""
    connections = getattr(_READ_CONNECTIONS, "items", None)
    if connections is None:
        connections = _READ_CONNECTIONS.items = OrderedDict()
    try:
        stat = shard_path.stat()
        fingerprint = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        fingerprint = None
    cached = connections.pop(shard_path, None)
    if cached and cached[0] == fingerprint:
        connections[shard_path] = cached
        return cached[1]
    if cached:
        cached[1].close()
    uri = shard_path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=_QUERY_TIMEOUT)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA mmap_size=268435456")
    connections[shard_path] = (fingerprint, conn)
    while len(connections) > _READ_CONNECTION_CACHE_MAX:
        _, (_, old_conn) = connections.popitem(last=False)
        old_conn.close()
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
    conn = _read_connection(shard_path)
    return [dict(row) for row in conn.execute(sql, parameters).fetchall()]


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
        wikis = await run_blocking(self._resolve_wikis, wiki_ids)
        query_text = query.strip()
        cache_key = (str(self.data_root.resolve()), tuple(sorted(wikis)), query_text.casefold(), limit, tuple(tag_filters))
        now = time.monotonic()
        with _SEARCH_CACHE_LOCK:
            cached = _SEARCH_CACHE.get(cache_key)
            if cached and now - cached[0] < _SEARCH_CACHE_TTL:
                _SEARCH_CACHE.move_to_end(cache_key)
                cached_response = cached[1]
            else:
                cached_response = None
            if cached and cached_response is None:
                _SEARCH_CACHE.pop(cache_key, None)
        if cached_response is not None:
            return {
                **cached_response,
                "results": [dict(row) for row in cached_response["results"]],
                "search_time_ms": int((time.perf_counter() - start) * 1000),
            }

        query_plan = _build_query_plan(query_text, tag_filters, wikis, limit)
        if query_plan is None:
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return {
                "results": [], "total": 0, "search_time_ms": elapsed_ms,
                "shards_queried": 0, "shards_available": 0, "shards_failed": 0,
            }

        shard_paths = await run_blocking(self._shard_paths, wikis)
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
            "shards_available": len(shard_paths),
            "shards_failed": shards_failed,
        }
        with _SEARCH_CACHE_LOCK:
            _SEARCH_CACHE[cache_key] = (time.monotonic(), response)
            _SEARCH_CACHE.move_to_end(cache_key)
            while len(_SEARCH_CACHE) > _SEARCH_CACHE_MAX:
                _SEARCH_CACHE.popitem(last=False)
        return response

    def _shard_paths(self, wikis: list[str] | None = None) -> list[Path]:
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
        paths: list[Path] = []
        for wiki in requested:
            cache_key = (self.data_root, wiki)
            with _SHARD_PATH_CACHE_LOCK:
                cached = _SHARD_PATH_CACHE.get(cache_key)
                if cached and cached[0] == directory_mtime:
                    _SHARD_PATH_CACHE.move_to_end(cache_key)
                    paths.extend(cached[1])
                    continue

            wiki_paths = tuple(
                shard_path
                for shard_number in range(self.shards)
                if (shard_path := self.data_root / f"{wiki}_shard_{shard_number:03d}.db").is_file()
            )
            with _SHARD_PATH_CACHE_LOCK:
                _SHARD_PATH_CACHE[cache_key] = (directory_mtime, wiki_paths)
                _SHARD_PATH_CACHE.move_to_end(cache_key)
                while len(_SHARD_PATH_CACHE) > _SHARD_PATH_CACHE_MAX:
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
            query_plan = query_plan or _build_query_plan(query, tag_filters, wikis, limit)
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
