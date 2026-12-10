"""Regression tests for Matrix filtering and result limits."""

import pytest


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"enabled": False, "registry_exists": True, "indexed": 0, "queued": 0, "errors": 0}, (False, "unavailable")),
        ({"enabled": True, "registry_exists": False, "indexed": 0, "queued": 0, "errors": 0}, (False, "unavailable")),
        ({"enabled": True, "registry_exists": True, "indexed": 0, "queued": 4, "errors": 0}, (True, "building")),
        ({"enabled": True, "registry_exists": True, "indexed": 0, "queued": 0, "errors": 0}, (True, "ready")),
        ({"enabled": True, "registry_exists": True, "indexed": 2, "queued": 0, "errors": 1}, (False, "unavailable")),
    ],
)
def test_matrix_health_reports_service_state(kwargs, expected):
    from api.routes.matrix import _matrix_health

    assert _matrix_health(**kwargs) == expected


@pytest.mark.asyncio
async def test_matrix_connection_configuration_applies_all_pragmas(tmp_path):
    import aiosqlite
    from services.matrix_indexer import MatrixIndexer

    async with aiosqlite.connect(tmp_path / "matrix-pragmas.db") as conn:
        await MatrixIndexer(data_root=tmp_path)._configure_connection(conn)
        assert (await (await conn.execute("PRAGMA journal_mode")).fetchone())[0].lower() == "wal"
        assert (await (await conn.execute("PRAGMA synchronous")).fetchone())[0] == 2
        assert (await (await conn.execute("PRAGMA mmap_size")).fetchone())[0] == 0
        assert (await (await conn.execute("PRAGMA busy_timeout")).fetchone())[0] == 5000
        assert (await (await conn.execute("PRAGMA wal_autocheckpoint")).fetchone())[0] == 100


@pytest.mark.asyncio
async def test_reindex_updates_one_docs_row_and_replaces_fts_content(tmp_path):
    import sqlite3
    from services.matrix_indexer import MatrixIndexer

    indexer = MatrixIndexer(data_root=tmp_path / "matrix", wiki_root=tmp_path / "wikis")
    await indexer.start()
    try:
        await indexer.index_document_async("main", "same-page", "Old title", "oldtoken")
        await indexer.join()
        await indexer.index_document_async("main", "same-page", "New title", "newtoken")
        await indexer.join()
    finally:
        await indexer.stop()

    with sqlite3.connect(indexer._get_shard_path("main", "same-page")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM docs WHERE doc_id = ?", ("same-page",)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM fts WHERE fts MATCH 'oldtoken'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM fts WHERE fts MATCH 'newtoken'").fetchone()[0] == 1


@pytest.mark.asyncio
async def test_filters_are_applied_before_shard_limit(tmp_path):
    from services.matrix_indexer import MatrixIndexer
    from services.matrix_searcher import MatrixSearcher

    indexer = MatrixIndexer(data_root=tmp_path / "matrix")
    indexer.shards = 1
    await indexer.start()
    try:
        for number in range(15):
            indexer.index_document("main", f"ordinary-{number}", "Needle", "needle", tags="ordinary")
        indexer.index_document("main", "wanted", "Needle", "needle extra words", tags="wanted")
        await indexer.join()
        searcher = MatrixSearcher(data_root=indexer.data_root)
        all_results = await searcher.search(["main"], "needle", limit=20)
        assert len(all_results["results"]) == 16
        filtered = await searcher.search(["main"], "needle", tags=["wanted"])
        assert [item["doc_id"] for item in filtered["results"]] == ["wanted"]
        with pytest.raises(ValueError):
            await searcher.search(["main"], "needle", limit=-1)
    finally:
        await indexer.stop()


@pytest.mark.asyncio
async def test_matrix_result_cache_is_invalidated_after_index_write(tmp_path):
    from services.matrix_indexer import MatrixIndexer
    from services.matrix_searcher import MatrixSearcher

    indexer = MatrixIndexer(data_root=tmp_path / "matrix", wiki_root=tmp_path / "wikis")
    indexer.shards = 1
    await indexer.start()
    try:
        await indexer.index_document_async("main", "cache-page", "Cache page", "originaltoken")
        await indexer.join()
        searcher = MatrixSearcher(data_root=indexer.data_root)
        before = await searcher.search(["main"], "originaltoken", limit=10)
        cached = await searcher.search(["main"], "originaltoken", limit=10)
        assert [row["doc_id"] for row in before["results"]] == ["cache-page"]
        assert [row["doc_id"] for row in cached["results"]] == ["cache-page"]

        await indexer.index_document_async("main", "cache-page", "Cache page", "updatedtoken")
        await indexer.join()
        assert (await searcher.search(["main"], "originaltoken", limit=10))["results"] == []
        assert [row["doc_id"] for row in (await searcher.search(["main"], "updatedtoken", limit=10))["results"]] == ["cache-page"]
    finally:
        await indexer.stop()


def test_unknown_wiki_validation_does_not_create_directory(tmp_project):
    from api.deps import require_wiki
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as error:
        require_wiki("missing-wiki")
    assert error.value.status_code == 404
    assert not (tmp_project / "wikis" / "missing-wiki").exists()


def test_search_shard_discovery_is_wiki_scoped_and_refreshes(tmp_path, monkeypatch):
    from pathlib import Path
    from services.matrix_searcher import MatrixSearcher

    data_root = tmp_path / "matrix"
    data_root.mkdir()
    target_zero = data_root / "target_shard_000.db"
    target_two = data_root / "target_shard_002.db"
    target_zero.touch()
    target_two.touch()
    (data_root / "unrelated_shard_000.db").touch()

    def reject_global_glob(self, pattern):
        if pattern == "*_shard_*.db":
            raise AssertionError("wiki-scoped discovery must not walk every shard")
        return original_glob(self, pattern)

    original_glob = Path.glob
    monkeypatch.setattr(Path, "glob", reject_global_glob)
    searcher = MatrixSearcher(data_root=data_root)
    searcher.shards = 3

    assert searcher._shard_paths(["target"]) == [target_zero, target_two]

    target_two.unlink()
    target_one = data_root / "target_shard_001.db"
    target_one.touch()
    assert searcher._shard_paths(["target"]) == [target_zero, target_one]


def test_indexer_stats_can_skip_duplicate_shard_scan(tmp_path, monkeypatch):
    from pathlib import Path
    from services.matrix_indexer import MatrixIndexer

    data_root = tmp_path / "matrix"
    data_root.mkdir()
    (data_root / "wiki_shard_000.db").touch()
    indexer = MatrixIndexer(data_root=data_root)

    original_glob = Path.glob

    def reject_shard_glob(self, pattern):
        if pattern == "*_shard_*.db":
            raise AssertionError("duplicate shard scan should be skipped")
        return original_glob(self, pattern)

    monkeypatch.setattr(Path, "glob", reject_shard_glob)
    stats = indexer.get_stats(include_shards=False)

    assert stats["shard_count"] == 0
    assert stats["queue_size"] == 0


@pytest.mark.asyncio
async def test_registry_keeps_same_document_id_in_different_wikis(tmp_path):
    import sqlite3
    from services.matrix_indexer import MatrixIndexer

    indexer = MatrixIndexer(data_root=tmp_path / "matrix")
    await indexer.start()
    try:
        for wiki in ("first", "second"):
            indexer.index_document(wiki, "shared", "Shared", "Content")
        await indexer.join()
        with sqlite3.connect(indexer._registry_path) as conn:
            assert conn.execute("SELECT count(*) FROM doc_registry").fetchone()[0] == 2
        indexer.remove_document("first", "shared")
        await indexer.join()
        with sqlite3.connect(indexer._registry_path) as conn:
            assert conn.execute("SELECT wiki_id FROM doc_registry").fetchall() == [("second",)]
    finally:
        await indexer.stop()


@pytest.mark.asyncio
async def test_matrix_search_only_opens_requested_wikis_shards(tmp_path):
    from services.matrix_indexer import MatrixIndexer
    from services.matrix_searcher import MatrixSearcher

    indexer = MatrixIndexer(data_root=tmp_path / "matrix")
    indexer.shards = 2
    await indexer.start()
    try:
        indexer.index_document("first", "first-page", "First page", "needle for first")
        indexer.index_document("second", "second-page", "Second page", "needle for second")
        await indexer.join()

        searcher = MatrixSearcher(data_root=indexer.data_root)
        first = await searcher.search(["first"], "needle")
        both = await searcher.search(["first", "second"], "needle")

        assert first["shards_available"] == 1
        assert first["shards_queried"] == 1
        assert {item["wiki"] for item in first["results"]} == {"first"}
        assert both["shards_available"] == 2
        assert both["shards_queried"] == 2
        assert {item["wiki"] for item in both["results"]} == {"first", "second"}
    finally:
        await indexer.stop()


def test_legacy_registry_migration_preserves_existing_rows(tmp_path):
    import sqlite3
    from services.matrix_indexer import MatrixIndexer

    root = tmp_path / "matrix"
    root.mkdir()
    with sqlite3.connect(root / "registry.db") as conn:
        conn.execute("CREATE TABLE doc_registry (doc_id TEXT PRIMARY KEY, wiki_id TEXT NOT NULL, "
                     "md_path TEXT NOT NULL, shard_name TEXT NOT NULL, last_updated TEXT NOT NULL)")
        conn.execute("INSERT INTO doc_registry VALUES ('shared', 'first', 'shared.md', 'first.db', '2026')")
    indexer = MatrixIndexer(data_root=root)
    indexer._init_registry()
    indexer._init_registry()
    with sqlite3.connect(root / "registry.db") as conn:
        conn.execute("INSERT INTO doc_registry VALUES ('shared', 'second', 'shared.md', 'second.db', '2026')")
        assert conn.execute("SELECT wiki_id FROM doc_registry ORDER BY wiki_id").fetchall() == [("first",), ("second",)]
import asyncio


def test_matrix_api_rebuild_skips_markdown_without_okf_type(tmp_path, monkeypatch):
    from api.routes import matrix

    root = tmp_path / "wikis"
    wiki_root = root / "main"
    wiki_root.mkdir(parents=True)
    plain = wiki_root / "readme.md"
    plain.write_text("# Readme\nPlain markdown.\n", encoding="utf-8")
    monkeypatch.setattr(matrix, "WIKIS_ROOT", root)

    class Indexer:
        calls = []

        async def index_document_async(self, **document):
            self.calls.append(document)

    indexer = Indexer()
    asyncio.run(matrix._index_markdown_file(indexer, "main", plain))
    assert indexer.calls == []

    concept = wiki_root / "future.md"
    concept.write_text(
        "---\ntype: Future-Type\ntitle: Future\n---\n# Content\n",
        encoding="utf-8",
    )
    asyncio.run(matrix._index_markdown_file(indexer, "main", concept))
    assert len(indexer.calls) == 1
    assert indexer.calls[0]["doc_type"] == "future-type"


def test_matrix_shard_read_closes_sqlite_connection(tmp_path, monkeypatch):
    import sqlite3
    import services.matrix_searcher as searcher

    shard = tmp_path / "sample.db"
    with sqlite3.connect(shard) as conn:
        conn.execute("CREATE TABLE sample (value TEXT)")
        conn.execute("INSERT INTO sample VALUES ('ok')")

    opened = []
    real_connect = sqlite3.connect

    def tracking_connect(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        opened.append(connection)
        return connection

    monkeypatch.setattr(searcher.sqlite3, "connect", tracking_connect)

    assert searcher._read_shard_rows(shard, "SELECT value FROM sample", ()) == [{"value": "ok"}]
    assert len(opened) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        opened[0].execute("SELECT 1")


def test_matrix_connection_setup_failure_closes_open_handle(tmp_path, monkeypatch):
    import services.matrix_searcher as searcher

    class Connection:
        row_factory = None
        closed = False

        def execute(self, _statement):
            raise OSError("simulated SQLite setup failure")

        def close(self):
            self.closed = True

    connection = Connection()
    monkeypatch.setattr(searcher.sqlite3, "connect", lambda *args, **kwargs: connection)

    with pytest.raises(OSError, match="simulated SQLite setup failure"):
        searcher._read_connection(tmp_path / "sample.db")

    assert connection.closed is True
