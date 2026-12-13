# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Projekt Matrix: persistenter Volltextindex auf SQLite-Shards.

Der Indexer schreibt Dokumente in ein Shard-Schema (``<wiki>_shard_NNN.db``)
unter ``MATRIX_DATA_ROOT``. Alle Schreibvorgänge laufen sequentiell über einen
asyncio.Queue-Worker, damit SQLite auf NAS-freundlichen Pragma-Einstellungen
(WAL, synchronous=FULL, busy_timeout) kollisionsfrei bedient wird.
"""

import asyncio

from services.async_utils import run_blocking
import hashlib
import logging
import sys
import threading
from datetime import datetime, UTC
from pathlib import Path

from core.config import MATRIX_DATA_ROOT, MATRIX_SHARDS, WIKIS_ROOT

log = logging.getLogger("llmwiking.matrix.indexer")

try:
    import aiosqlite
except ImportError:  # pragma: no cover
    aiosqlite = None

# NAS-sichere Pragma-Konfiguration für jede Shard-Verbindung.
_DEFAULT_PRAGMAS = {
    "journal_mode": "WAL",
    "synchronous": "FULL",
    "mmap_size": 0,
    "busy_timeout": 5000,
    "wal_autocheckpoint": 100,
}

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS docs (
    doc_id        TEXT PRIMARY KEY,
    wiki_id       TEXT NOT NULL,
    title         TEXT NOT NULL,
    tags          TEXT NOT NULL DEFAULT '',
    md_path       TEXT NOT NULL DEFAULT '',
    doc_type      TEXT NOT NULL DEFAULT 'concept',
    content_length INTEGER NOT NULL DEFAULT 0,
    updated_at    TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(
    title,
    content,
    tags,
    tokenize='porter unicode61'
);
"""

_REGISTRY_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS doc_registry (
    doc_id       TEXT NOT NULL,
    wiki_id      TEXT NOT NULL,
    md_path      TEXT NOT NULL DEFAULT '',
    shard_name   TEXT NOT NULL,
    last_updated TEXT NOT NULL,
    PRIMARY KEY (wiki_id, doc_id)
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class MatrixIndexer:
    """Sequentieller Volltext-Indexer auf SQLite-Shards."""

    SHARDS = MATRIX_SHARDS
    MAX_PENDING_JOBS = 64
    MAX_BATCH_JOBS = 64
    BATCH_WINDOW_SECONDS = 0.05

    def __init__(
        self,
        data_root: str | Path | None = None,
        wiki_root: str | Path | None = None,
    ) -> None:
        self.data_root = Path(data_root or MATRIX_DATA_ROOT)
        self.wiki_root = Path(wiki_root or WIKIS_ROOT)
        self.shards = int(getattr(self, "SHARDS", 0) or MATRIX_SHARDS)
        # Bound queued document bodies. An unlimited queue let bulk syncs retain
        # the entire wiki in RAM while SQLite drained jobs one at a time.
        self._write_queue: asyncio.Queue = asyncio.Queue(maxsize=self.MAX_PENDING_JOBS)
        self._worker_task: asyncio.Task | None = None
        self._running = False
        self._stats: dict = {"indexed": 0, "errors": 0, "queue_peak": 0, "batches": 0, "batched_jobs": 0}
        self._stats_lock = threading.RLock()
        self._registry_path = self.data_root / "registry.db"

    # ──────────────────────────────────────────────────────────── Lebenszyklus
    async def start(self) -> None:
        """Öffnet das Datenverzeichnis und startet den Schreib-Worker."""
        await run_blocking(self.data_root.mkdir, parents=True, exist_ok=True)
        self._running = True
        self._worker_task = asyncio.create_task(self._write_worker())
        await run_blocking(self._init_registry)
        log.info("MatrixIndexer gestartet: root=%s shards=%d", self.data_root, self.shards)

    async def stop(self) -> None:
        """Signalisiert dem Worker das Ende und wartet auf dessen Abschluss."""
        if not self._running:
            return
        self._running = False
        try:
            await asyncio.wait_for(self._write_queue.put(None), timeout=30)
            if self._worker_task:
                await asyncio.wait_for(self._worker_task, timeout=30)
        except asyncio.TimeoutError:
            log.warning(
                "MatrixIndexer.stop: queue/worker timeout (30s) – worker task will be cancelled"
            )
            if self._worker_task:
                self._worker_task.cancel()
                try:
                    await self._worker_task
                except (asyncio.CancelledError, Exception):
                    pass
        except Exception:
            log.exception("MatrixIndexer.stop: Worker räumt nicht auf")
        finally:
            self._worker_task = None

    # ──────────────────────────────────────────────────────── Öffentliche API
    def index_document(
        self,
        wiki_id: str,
        doc_id: str,
        title: str,
        content: str,
        tags: str = "",
        md_path: str = "",
        doc_type: str = "concept",
    ) -> bool:
        """Reiht ein Dokument zur Indexierung ein. Retourniert True, wenn angenommen."""
        if not self._running or not doc_id:
            return False
        try:
            self._write_queue.put_nowait(self._index_job(
                wiki_id, doc_id, title, content, tags, md_path, doc_type
            ))
        except asyncio.QueueFull:
            return False
        with self._stats_lock:
            self._stats["queue_peak"] = max(
                self._stats["queue_peak"], self._write_queue.qsize()
            )
        return True

    @staticmethod
    def _index_job(wiki_id, doc_id, title, content, tags, md_path, doc_type):
        return {
            "_action": "index", "wiki_id": wiki_id, "doc_id": doc_id,
            "title": title, "content": content, "tags": tags,
            "md_path": md_path, "doc_type": doc_type,
        }

    async def index_document_async(
        self, wiki_id: str, doc_id: str, title: str, content: str,
        tags: str = "", md_path: str = "", doc_type: str = "concept",
    ) -> bool:
        """Enqueue with backpressure instead of rejecting a busy indexer."""
        if not self._running or not doc_id:
            return False
        await self._write_queue.put(
            self._index_job(wiki_id, doc_id, title, content, tags, md_path, doc_type)
        )
        with self._stats_lock:
            self._stats["queue_peak"] = max(self._stats["queue_peak"], self._write_queue.qsize())
        return True

    def remove_document(self, wiki_id: str, doc_id: str) -> bool:
        """Reiht das Entfernen eines Dokuments ein."""
        if not self._running or not doc_id:
            return False
        try:
            self._write_queue.put_nowait(
                {"_action": "delete", "wiki_id": wiki_id, "doc_id": doc_id}
            )
        except asyncio.QueueFull:
            return False
        return True

    async def remove_document_async(self, wiki_id: str, doc_id: str) -> bool:
        """Enqueue a delete with backpressure."""
        if not self._running or not doc_id:
            return False
        await self._write_queue.put({"_action": "delete", "wiki_id": wiki_id, "doc_id": doc_id})
        return True

    def get_stats(self, *, include_shards: bool = True) -> dict:
        """Liefert Kennzahlen des Indexes (Shard-Anzahl, Größen, Queue)."""
        shard_count = 0
        total_size = 0
        registry_size = 0
        try:
            if include_shards:
                for f in self.data_root.glob("*_shard_*.db"):
                    shard_count += 1
                    try:
                        total_size += f.stat().st_size
                    except OSError:
                        pass
            try:
                registry_size = self._registry_path.stat().st_size
            except OSError:
                registry_size = 0
        except Exception:
            pass
        with self._stats_lock:
            stats = dict(self._stats)
        return {
            "shard_count": shard_count,
            "total_size_bytes": total_size,
            "registry_size_bytes": registry_size,
            "queue_size": self._write_queue.qsize() if self._running else 0,
            "indexed": stats["indexed"],
            "errors": stats["errors"],
            "queue_peak": stats["queue_peak"],
            "batches": stats["batches"],
            "batched_jobs": stats["batched_jobs"],
            "running": self._running,
        }

    def join(self) -> asyncio.Future:
        """Gibt ein Awaitable zurück, das abschließt, sobald die Queue leer ist."""
        return self._write_queue.join()

    # ────────────────────────────────────────────────────────────── Internals
    async def _write_worker(self) -> None:
        """Coalesce nearby jobs while preserving order and bounded queue memory."""
        while True:
            try:
                job = await self._write_queue.get()
            except asyncio.CancelledError:
                # Bei Abbruch (stop-Timeout) kein task_done aufrufen,
                # sonst würde der join()-Zähler negativ werden.
                return
            if job is None:
                self._write_queue.task_done()
                return
            batch = [job]
            stop_after_batch = False
            deadline = asyncio.get_running_loop().time() + self.BATCH_WINDOW_SECONDS
            while len(batch) < self.MAX_BATCH_JOBS:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    break
                try:
                    following = await asyncio.wait_for(self._write_queue.get(), timeout=remaining)
                except asyncio.TimeoutError:
                    break
                if following is None:
                    self._write_queue.task_done()
                    stop_after_batch = True
                    break
                batch.append(following)

            cursor = 0
            while cursor < len(batch):
                current = batch[cursor]
                group = [current]
                shard = self._get_shard_path(current["wiki_id"], current["doc_id"]) if current["_action"] == "index" else None
                if shard is not None:
                    next_index = cursor + 1
                    while next_index < len(batch):
                        candidate = batch[next_index]
                        if candidate["_action"] != "index" or self._get_shard_path(
                            candidate["wiki_id"], candidate["doc_id"]
                        ) != shard:
                            break
                        group.append(candidate)
                        next_index += 1
                try:
                    if len(group) > 1:
                        await self._do_index_batch(group)
                        with self._stats_lock:
                            self._stats["batches"] += 1
                            self._stats["batched_jobs"] += len(group)
                        for item in group:
                            self._mark_job_success(item)
                    else:
                        await self._do_index(current) if current["_action"] == "index" else await self._do_delete(current)
                        self._mark_job_success(current)
                except Exception:
                    for item in group:
                        self._record_job_error(item)
                finally:
                    for _ in group:
                        self._write_queue.task_done()
                cursor += len(group)
            if stop_after_batch:
                return

    def _mark_job_success(self, job: dict) -> None:
        from services.matrix_searcher import invalidate_search_cache
        invalidate_search_cache(job.get("wiki_id"))
        if job["_action"] == "index":
            with self._stats_lock:
                self._stats["indexed"] += 1

    def _record_job_error(self, job: dict) -> None:
        with self._stats_lock:
            self._stats["errors"] += 1
        log.error(
            "MatrixIndexer: Job fehlgeschlagen (%s %s/%s)",
            job["_action"], job.get("wiki_id", "?"), job.get("doc_id", "?"),
            exc_info=True,
        )
        try:
            from services.errorlog import append_error
            append_error(
                "matrix",
                f"Index-/Delete-Job fehlgeschlagen "
                f"({job['_action']} {job.get('wiki_id', '?')}/{job.get('doc_id', '?')})",
                exc=sys.exc_info()[1],
            )
        except Exception:
            pass

    def _get_shard_path(self, wiki_id: str, doc_id: str) -> Path:
        digest = hashlib.md5(f"{wiki_id}::{doc_id}".encode("utf-8")).hexdigest()
        shard_no = int(digest, 16) % self.shards
        return self.data_root / f"{wiki_id}_shard_{shard_no:03d}.db"

    def _init_registry(self) -> None:
        import sqlite3

        self.data_root.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._registry_path))
        try:
            conn.executescript(_REGISTRY_SCHEMA_SQL)
            conn.execute("BEGIN IMMEDIATE")
            columns = conn.execute("PRAGMA table_info(doc_registry)").fetchall()
            primary_key = [row[1] for row in sorted(columns, key=lambda row: row[5]) if row[5]]
            if primary_key == ["doc_id"]:
                conn.execute("ALTER TABLE doc_registry RENAME TO doc_registry_legacy")
                conn.execute(_REGISTRY_SCHEMA_SQL)
                conn.execute(
                    "INSERT INTO doc_registry SELECT doc_id, wiki_id, md_path, shard_name, last_updated "
                    "FROM doc_registry_legacy"
                )
                conn.execute("DROP TABLE doc_registry_legacy")
            conn.commit()
        finally:
            conn.close()

    async def _configure_connection(self, conn: aiosqlite.Connection) -> None:
        statements = "\n".join(
            f"PRAGMA {name}={value};" for name, value in _DEFAULT_PRAGMAS.items()
        )
        await conn.executescript(statements)

    async def _do_index(self, job: dict) -> None:
        await self._do_index_batch([job])

    async def _do_index_batch(self, jobs: list[dict]) -> None:
        from services.tags import extract_tags, normalize_tag
        prepared = []
        for job in jobs:
            wiki_id, doc_id = job["wiki_id"], job["doc_id"]
            md_path = job.get("md_path", "") or doc_id
            tags = job.get("tags", "") or ""
            tag_list = (
                [t.strip() for t in tags.split(",") if t.strip()]
                if isinstance(tags, str)
                else [t for t in tags if isinstance(t, str) and t.strip()]
            )
            normalized_tags = []
            for tag in tag_list:
                normalized = normalize_tag(tag)
                if normalized and normalized not in normalized_tags:
                    normalized_tags.append(normalized)
            tag_list = normalized_tags
            content = job.get("content", "") or ""
            if content:
                for tag in extract_tags(content):
                    normalized = normalize_tag(tag)
                    if normalized and normalized not in tag_list:
                        tag_list.append(normalized)
            title = job.get("title", "") or doc_id.replace("-", " ").title()
            prepared.append((
                wiki_id, doc_id, title, content, ",".join(tag_list), md_path,
                job.get("doc_type", "concept"), _now(), tag_list,
            ))
        shard = self._get_shard_path(jobs[0]["wiki_id"], jobs[0]["doc_id"])
        await run_blocking(shard.parent.mkdir, parents=True, exist_ok=True)
        # Announce all terms before committing. Interrupted updates only add
        # false positives; they cannot make an indexed term disappear.
        bloom_ready = True
        lock_file = None
        try:
            from services.matrix_bloom import acquire_sidecar_lock, announce_document_terms
            lock_file = await run_blocking(acquire_sidecar_lock, shard)
            for _, _, title, content, _, _, _, _, tag_list in prepared:
                bloom_ready = bool(await run_blocking(
                    announce_document_terms, shard, title, content, tag_list,
                    lock_file=lock_file,
                )) and bloom_ready
        except Exception as exc:
            bloom_ready = False
            log.warning("Bloom sidecar lock/update skipped for %s: %s", shard, exc)
        if not bloom_ready:
            from services.matrix_bloom import invalidate_filter
            await run_blocking(invalidate_filter, shard)
        try:
            async with aiosqlite.connect(str(shard), timeout=10) as conn:
                await self._configure_connection(conn)
                await conn.executescript(_SCHEMA_SQL)
                for wiki_id, doc_id, title, content, tags_joined, md_path, doc_type, updated_at, _ in prepared:
                    await conn.execute(
                        "DELETE FROM fts WHERE rowid IN (SELECT rowid FROM docs WHERE doc_id = ?)",
                        (doc_id,),
                    )
                    async with conn.execute(
                        "INSERT INTO docs "
                        "(doc_id, wiki_id, title, tags, md_path, doc_type, content_length, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                        "ON CONFLICT(doc_id) DO UPDATE SET "
                        "wiki_id=excluded.wiki_id, title=excluded.title, tags=excluded.tags, "
                        "md_path=excluded.md_path, doc_type=excluded.doc_type, "
                        "content_length=excluded.content_length, updated_at=excluded.updated_at "
                        "RETURNING rowid",
                        (doc_id, wiki_id, title, tags_joined, md_path, doc_type,
                         len(content.encode("utf-8")), updated_at),
                    ) as cur:
                        row = await cur.fetchone()
                        new_rowid = row[0] if row else None
                    if new_rowid is not None:
                        await conn.execute(
                            "INSERT INTO fts(rowid, title, content, tags) VALUES (?, ?, ?, ?)",
                            (new_rowid, title, content, tags_joined),
                        )
                await conn.commit()

            if bloom_ready:
                try:
                    from services.matrix_bloom import mark_database_current
                    bloom_ready = bool(await run_blocking(
                        mark_database_current, shard, lock_file=lock_file
                    ))
                except Exception as exc:
                    bloom_ready = False
                    log.warning("Bloom sidecar fingerprint update skipped for %s: %s", shard, exc)
            if not bloom_ready:
                from services.matrix_bloom import invalidate_filter
                await run_blocking(invalidate_filter, shard)
        finally:
            if lock_file is not None:
                from services.matrix_bloom import release_sidecar_lock
                await run_blocking(release_sidecar_lock, lock_file)
        for wiki_id, doc_id, _title, _content, _tags_joined, md_path, _doc_type, _updated_at, _tags in prepared:
            await self._update_registry(wiki_id, doc_id, md_path, shard.name)

    async def _do_delete(self, job: dict) -> None:
        wiki_id = job["wiki_id"]
        doc_id = job["doc_id"]
        shard = self._get_shard_path(wiki_id, doc_id)
        if not await run_blocking(shard.exists):
            await self._remove_registry(wiki_id, doc_id)
            return

        lock_file = None
        try:
            from services.matrix_bloom import acquire_sidecar_lock
            lock_file = await run_blocking(acquire_sidecar_lock, shard)
        except Exception as exc:
            log.warning("Bloom sidecar lock skipped for delete %s: %s", shard, exc)
        try:
            async with aiosqlite.connect(str(shard), timeout=10) as conn:
                await self._configure_connection(conn)
                async with conn.execute(
                    "SELECT rowid FROM docs WHERE doc_id = ?", (doc_id,)
                ) as cur:
                    row = await cur.fetchone()
                if row is not None:
                    await conn.execute("DELETE FROM fts WHERE rowid = ?", (row[0],))
                await conn.execute("DELETE FROM docs WHERE doc_id = ?", (doc_id,))
                await conn.commit()
            try:
                from services.matrix_bloom import mark_database_current
                current = await run_blocking(
                    mark_database_current, shard, lock_file=lock_file
                ) if lock_file is not None else False
            except Exception as exc:
                current = False
                log.warning("Bloom sidecar fingerprint update skipped for %s: %s", shard, exc)
            if not current:
                from services.matrix_bloom import invalidate_filter
                await run_blocking(invalidate_filter, shard)
        finally:
            if lock_file is not None:
                from services.matrix_bloom import release_sidecar_lock
                await run_blocking(release_sidecar_lock, lock_file)
        await self._remove_registry(wiki_id, doc_id)

    async def _update_registry(self, wiki_id: str, doc_id: str, md_path: str, shard_name: str) -> None:
        import sqlite3

        def _write() -> None:
            conn = sqlite3.connect(str(self._registry_path), timeout=10)
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO doc_registry "
                    "(doc_id, wiki_id, md_path, shard_name, last_updated) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (doc_id, wiki_id, md_path, shard_name, _now()),
                )
                conn.commit()
            finally:
                conn.close()

        await run_blocking(_write)

    async def _remove_registry(self, wiki_id: str, doc_id: str) -> None:
        import sqlite3

        def _write() -> None:
            conn = sqlite3.connect(str(self._registry_path), timeout=10)
            try:
                conn.execute("DELETE FROM doc_registry WHERE wiki_id = ? AND doc_id = ?", (wiki_id, doc_id))
                conn.commit()
            finally:
                conn.close()

        await run_blocking(_write)
