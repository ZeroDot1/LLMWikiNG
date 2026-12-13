# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recall-safe Bloom metadata for pruning SQLite FTS shards.

Bloom filters may produce false positives, but this module treats every missing,
corrupt, stale, or unsupported sidecar as "unknown" and searches that shard.
Query terms use SQLite's own ``porter unicode61`` tokenizer, matching the FTS
index semantics. Text queries use OR semantics, so a shard is skipped only when
none of its query terms can be present. Tag filters are ANDed separately.
"""

from __future__ import annotations

from collections import OrderedDict
from contextlib import closing, contextmanager, nullcontext
import fcntl
import hashlib
import os
from pathlib import Path
import sqlite3
import struct
import threading
import time

_MAGIC = b"LLMWB2\0"
_BIT_BYTES = 8192
_HASH_COUNT = 6
_BIT_COUNT = _BIT_BYTES * 8
_CACHE_MAX_ENTRIES = 2048
_CACHE_MAX_BYTES = 12 * 1024 * 1024
_CACHE_LOCK = threading.RLock()
_BLOOM_CACHE: OrderedDict[Path, tuple[float, int, tuple[int, ...], bytes]] = OrderedDict()
_BLOOM_CACHE_BYTES = 0


def tokenize_fts(text: str) -> set[str]:
    """Tokenize using the exact porter/unicode61 tokenizer configured on FTS."""
    if not text:
        return set()
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute(
            "CREATE VIRTUAL TABLE terms USING fts5(value, tokenize='porter unicode61')"
        )
        connection.execute("CREATE VIRTUAL TABLE vocab USING fts5vocab(terms, 'row')")
        connection.execute("INSERT INTO terms(value) VALUES (?)", (text,))
        return {row[0] for row in connection.execute("SELECT term FROM vocab")}


def _signature(database: Path) -> tuple[int, ...]:
    """Fingerprint both SQLite database and WAL, including replacement identity."""
    values = []
    for index, path in enumerate((database, Path(str(database) + "-wal"))):
        try:
            stat = path.stat()
            # Read-only SQLite connections may materialize an empty WAL file;
            # it carries no database state and must not invalidate a backfill.
            if index == 1 and stat.st_size == 0:
                values.extend((0, 0, 0, 0))
                continue
            values.extend((stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size))
        except OSError:
            values.extend((0, 0, 0, 0))
    return tuple(values)


def _sidecar(database: Path) -> Path:
    return database.with_suffix(".bloom")


def _positions(term: str):
    digest = hashlib.blake2b(term.encode("utf-8"), digest_size=16).digest()
    first, second = struct.unpack(">QQ", digest)
    second |= 1
    for index in range(_HASH_COUNT):
        yield (first + index * second) % _BIT_COUNT


def _add(bits: bytearray, term: str) -> None:
    for position in _positions(term):
        bits[position >> 3] |= 1 << (position & 7)


def _contains(bits: bytes, term: str) -> bool:
    return all(bits[position >> 3] & (1 << (position & 7)) for position in _positions(term))


def _read_sidecar(path: Path) -> tuple[tuple[int, ...], bytes] | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    expected = len(_MAGIC) + 64 + _BIT_BYTES
    if len(data) != expected or not data.startswith(_MAGIC):
        return None
    signature = struct.unpack(">QQQQQQQQ", data[len(_MAGIC):len(_MAGIC) + 64])
    return signature, data[-_BIT_BYTES:]


def _write_sidecar(path: Path, database_signature: tuple[int, ...], bits: bytes) -> None:
    payload = _MAGIC + struct.pack(">QQQQQQQQ", *database_signature) + bits
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(payload)
    os.replace(temp, path)


def acquire_sidecar_lock(database: Path):
    """Hold the cross-process shard metadata lock across a database write."""
    lock_path = _sidecar(Path(database)).with_suffix(".bloom.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = open(lock_path, "a+b")
    fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
    return lock_file


def release_sidecar_lock(lock_file) -> None:
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        lock_file.close()


@contextmanager
def _sidecar_lock(database: Path):
    lock_file = acquire_sidecar_lock(database)
    try:
        yield lock_file
    finally:
        release_sidecar_lock(lock_file)


def _existing_terms(database: Path) -> tuple[set[str], set[str]] | None:
    """Read normalized FTS vocabulary and indexed tags from a legacy shard."""
    if not database.exists():
        return set(), set()
    uri = database.resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as connection:
            connection.execute(
                "CREATE VIRTUAL TABLE temp.fts_terms USING fts5vocab(main, fts, 'row')"
            )
            terms = {row[0] for row in connection.execute("SELECT term FROM temp.fts_terms")}
            raw_tags = [row[0] for row in connection.execute("SELECT tags FROM main.docs")]
    except sqlite3.Error:
        return None
    from services.tags import normalize_tag
    tags = {
        normalize_tag(tag)
        for value in raw_tags
        for tag in value.split(",")
        if normalize_tag(tag)
    }
    return terms, tags


def _drop_cached(path: Path) -> None:
    global _BLOOM_CACHE_BYTES
    cached = _BLOOM_CACHE.pop(path, None)
    if cached:
        _BLOOM_CACHE_BYTES = max(0, _BLOOM_CACHE_BYTES - len(cached[3]))


def announce_document_terms(
    database: Path, title: str, content: str, tags: list[str], *, lock_file=None
) -> bool:
    """Add terms before the SQLite write; interrupted writes only add false positives."""
    global _BLOOM_CACHE_BYTES
    database = Path(database)
    sidecar = _sidecar(database)
    query_terms = tokenize_fts(f"{title}\n{content}\n{','.join(tags)}")
    from services.tags import normalize_tag
    tag_terms = {normalize_tag(tag) for tag in tags if normalize_tag(tag)}

    with _CACHE_LOCK:
        _drop_cached(sidecar)
        lock_context = nullcontext(lock_file) if lock_file is not None else _sidecar_lock(database)
        with lock_context:
            signature = _signature(database)
            existing = _read_sidecar(sidecar)
            if existing and existing[0] == signature:
                bits = bytearray(existing[1])
            else:
                indexed = _existing_terms(database)
                if indexed is None:
                    return False
                terms, indexed_tags = indexed
                bits = bytearray(_BIT_BYTES)
                for term in terms:
                    _add(bits, term)
                for tag in indexed_tags:
                    _add(bits, "tag:" + tag)
            for term in query_terms:
                _add(bits, term)
            for tag in tag_terms:
                _add(bits, "tag:" + tag)
            _write_sidecar(sidecar, signature, bytes(bits))
        return True


def mark_database_current(database: Path, *, lock_file=None) -> bool:
    """Publish the new DB fingerprint after the pre-announced write commits."""
    global _BLOOM_CACHE_BYTES
    database = Path(database)
    sidecar = _sidecar(database)
    with _CACHE_LOCK:
        _drop_cached(sidecar)
        try:
            lock_context = nullcontext(lock_file) if lock_file is not None else _sidecar_lock(database)
            with lock_context:
                existing = _read_sidecar(sidecar)
                if existing:
                    _write_sidecar(sidecar, _signature(database), existing[1])
                    return True
                return False
        except OSError:
            # Missing/old sidecars always disable pruning and preserve recall.
            return False


def ensure_sidecar(database: Path) -> bool:
    """Backfill a legacy/missing filter from a stable read-only shard snapshot."""
    database = Path(database)
    sidecar = _sidecar(database)
    if not database.is_file():
        return False
    try:
        with _sidecar_lock(database):
            signature = _signature(database)
            current = _read_sidecar(sidecar)
            if current and current[0] == signature:
                return True
            indexed = _existing_terms(database)
            if indexed is None or _signature(database) != signature:
                return False
            terms, tags = indexed
            bits = bytearray(_BIT_BYTES)
            for term in terms:
                _add(bits, term)
            for tag in tags:
                _add(bits, "tag:" + tag)
            if _signature(database) != signature:
                return False
            _write_sidecar(sidecar, signature, bytes(bits))
            return True
    except OSError:
        return False


def invalidate_filter(database: Path) -> None:
    """Remove a sidecar when an index update cannot be reflected safely."""
    sidecar = _sidecar(Path(database))
    with _CACHE_LOCK:
        _drop_cached(sidecar)
        try:
            sidecar.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            # Its old fingerprint still mismatches the changed DB/WAL and will
            # force a full shard search if unlinking is unavailable.
            try:
                sidecar.write_bytes(b"")
            except OSError:
                pass


def _load_filter(database: Path, ttl_seconds: int) -> bytes | None:
    global _BLOOM_CACHE_BYTES
    sidecar = _sidecar(database)
    now = time.monotonic()
    try:
        stat = sidecar.stat()
        sidecar_mtime = stat.st_mtime_ns
    except OSError:
        return None
    database_signature = _signature(database)
    with _CACHE_LOCK:
        cached = _BLOOM_CACHE.get(sidecar)
        if cached and cached[1] == sidecar_mtime and cached[2] == database_signature:
            if now - cached[0] < ttl_seconds:
                _BLOOM_CACHE[sidecar] = (now, cached[1], cached[2], cached[3])
                _BLOOM_CACHE.move_to_end(sidecar)
                return cached[3]
            _drop_cached(sidecar)
        elif cached:
            _drop_cached(sidecar)
        data = _read_sidecar(sidecar)
        if not data or data[0] != database_signature:
            _drop_cached(sidecar)
            return None
        bits = data[1]
        if ttl_seconds > 0:
            _BLOOM_CACHE[sidecar] = (now, sidecar_mtime, database_signature, bits)
            _BLOOM_CACHE.move_to_end(sidecar)
            _BLOOM_CACHE_BYTES += len(bits)
            while len(_BLOOM_CACHE) > _CACHE_MAX_ENTRIES or _BLOOM_CACHE_BYTES > _CACHE_MAX_BYTES:
                _, removed = _BLOOM_CACHE.popitem(last=False)
                _BLOOM_CACHE_BYTES = max(0, _BLOOM_CACHE_BYTES - len(removed[3]))
        return bits


def prune_shards(
    databases: list[Path], query_terms: set[str], tags: list[str], ttl_seconds: int
) -> tuple[list[Path], int]:
    """Skip only shards proven irrelevant by a valid filter; unknown stays searchable."""
    from services.tags import normalize_tag

    kept = []
    pruned = 0
    normalized_tags = [normalize_tag(tag) for tag in tags]
    # Precompute bit positions once per query instead of re-hashing for every shard.
    term_positions = [tuple(_positions(term)) for term in query_terms]
    tag_positions = [tuple(_positions("tag:" + tag)) for tag in normalized_tags]
    for database in databases:
        # With TTL zero, read the sidecar for this request but do not retain its
        # bytes in process memory; zero means immediate release, not no filter.
        bits = _load_filter(database, ttl_seconds)
        if bits is None:
            kept.append(database)
            continue
        text_possible = not term_positions or any(
            all(bits[pos >> 3] & (1 << (pos & 7)) for pos in positions)
            for positions in term_positions
        )
        tags_possible = all(
            all(bits[pos >> 3] & (1 << (pos & 7)) for pos in positions)
            for positions in tag_positions
        )
        if text_possible and tags_possible:
            kept.append(database)
        else:
            pruned += 1
    return kept, pruned


def cache_stats() -> dict[str, int]:
    with _CACHE_LOCK:
        return {"bloom_entries": len(_BLOOM_CACHE), "bloom_estimated_bytes": _BLOOM_CACHE_BYTES}


def clear_cache() -> tuple[int, int]:
    global _BLOOM_CACHE_BYTES
    with _CACHE_LOCK:
        count, size = len(_BLOOM_CACHE), _BLOOM_CACHE_BYTES
        _BLOOM_CACHE.clear()
        _BLOOM_CACHE_BYTES = 0
    return count, size


def evict_expired(ttl_seconds: int, now: float | None = None) -> int:
    global _BLOOM_CACHE_BYTES
    now = time.monotonic() if now is None else now
    with _CACHE_LOCK:
        expired = [path for path, item in _BLOOM_CACHE.items() if ttl_seconds == 0 or now - item[0] >= ttl_seconds]
        for path in expired:
            _drop_cached(path)
        return len(expired)
