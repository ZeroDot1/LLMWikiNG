# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.cache – WikiCache In-Memory-Cache."""

import time
from pathlib import Path

import pytest

from services.cache import WikiCache


class TestWikiCache:
    """Tests für den WikiCache."""

    def test_set_and_get(self, tmp_path):
        cache = WikiCache(max_age_seconds=60)
        cache.set("key1", {"data": "test"}, tmp_path)
        result = cache.get("key1", tmp_path)
        assert result == {"data": "test"}

    def test_get_nonexistent_key(self, tmp_path):
        cache = WikiCache()
        assert cache.get("nonexistent", tmp_path) is None

    def test_same_key_cannot_return_data_from_another_root(self, tmp_path):
        cache = WikiCache()
        cache.set("pages:main", ["private-page"], tmp_path / "first")
        assert cache.get("pages:main", tmp_path / "second") is None

    def test_wiki_invalidation_refreshes_all_wiki_graph(self, tmp_path):
        from services.cache import get_cache, invalidate_wiki_cache

        cache = get_cache()
        cache.clear()
        cache.set("pages:main", ["old-page"], tmp_path)
        cache.set("graph:__all__", {"nodes": ["old-page"]}, None)
        cache.set("multi-graph:main", {"nodes": ["old-page"]}, tmp_path)
        cache.set("multi-graph:__all__", {"nodes": ["old-page"]}, None)
        cache.set("pages:other", ["keep"], tmp_path)
        invalidate_wiki_cache("main")
        assert cache.get("pages:main", tmp_path) is None
        assert cache.get("graph:__all__", None) is None
        assert cache.get("multi-graph:main", tmp_path) is None
        assert cache.get("multi-graph:__all__", None) is None
        assert cache.get("pages:other", tmp_path) == ["keep"]
        cache.clear()

    def test_cache_invalidated_explicitly_after_file_change(self, tmp_path):
        """Mutations invalidate the affected cache key without a directory scan."""
        cache = WikiCache(max_age_seconds=300)
        (tmp_path / "test.md").write_text("original")
        cache.set("key1", [1, 2, 3], tmp_path)

        # Noch gültig
        assert cache.get("key1", tmp_path) == [1, 2, 3]

        # A writer changes the file and invalidates its affected cache key.
        (tmp_path / "test.md").write_text("modified")
        cache.invalidate("key1")
        assert cache.get("key1", tmp_path) is None

    def test_cache_invalidated_explicitly_after_new_file(self, tmp_path):
        cache = WikiCache(max_age_seconds=300)
        cache.set("key1", "value", tmp_path)
        assert cache.get("key1", tmp_path) == "value"

        # A writer adds a file and invalidates its affected cache prefix.
        (tmp_path / "new.md").write_text("new")
        cache.invalidate_prefix("key")
        assert cache.get("key1", tmp_path) is None

    def test_cache_expires_by_time(self, tmp_path):
        cache = WikiCache(max_age_seconds=0)  # Sofort abgelaufen
        cache.set("key1", "value", tmp_path)
        assert cache.get("key1", tmp_path) is None

    def test_invalidate_specific_key(self, tmp_path):
        cache = WikiCache(max_age_seconds=300)
        cache.set("a", 1, tmp_path)
        cache.set("b", 2, tmp_path)
        cache.invalidate("a")
        assert cache.get("a", tmp_path) is None
        assert cache.get("b", tmp_path) == 2

    def test_invalidate_prefix(self, tmp_path):
        cache = WikiCache(max_age_seconds=300)
        cache.set("pages:main", [1], tmp_path)
        cache.set("pages:test", [2], tmp_path)
        cache.set("graph:main", [3], tmp_path)
        cache.invalidate_prefix("pages:")
        assert cache.get("pages:main", tmp_path) is None
        assert cache.get("pages:test", tmp_path) is None
        assert cache.get("graph:main", tmp_path) == [3]

    def test_clear_all(self, tmp_path):
        cache = WikiCache(max_age_seconds=300)
        cache.set("a", 1, tmp_path)
        cache.set("b", 2, tmp_path)
        cache.clear()
        assert cache.get("a", tmp_path) is None
        assert cache.get("b", tmp_path) is None

    def test_stats(self, tmp_path):
        cache = WikiCache(max_age_seconds=300)
        cache.set("a", 1, tmp_path)
        cache.set("b", 2, tmp_path)
        stats = cache.stats()
        assert stats["entries"] == 2
        assert set(stats["keys"]) == {"a", "b"}

    def test_cache_get_does_not_walk_directory(self, tmp_path, monkeypatch):
        cache = WikiCache()
        cache.set("key", "value", tmp_path)
        monkeypatch.setattr(Path, "rglob", lambda *_: (_ for _ in ()).throw(AssertionError()))
        assert cache.get("key", tmp_path) == "value"

    def test_cache_none_value(self, tmp_path):
        """None-Werte sollten korrekt gespeichert/abgerufen werden."""
        cache = WikiCache(max_age_seconds=300)
        cache.set("key1", None, tmp_path)
        assert cache.get("key1", tmp_path) is None

    def test_overwrite_existing_key(self, tmp_path):
        cache = WikiCache(max_age_seconds=300)
        cache.set("key1", "old", tmp_path)
        cache.set("key1", "new", tmp_path)
        assert cache.get("key1", tmp_path) == "new"

    def test_thread_safety_concurrent_access(self, tmp_path):
        """Einfacher Test für Thread-Safety."""
        import threading
        cache = WikiCache(max_age_seconds=300)
        errors = []

        def writer():
            for i in range(100):
                cache.set(f"key{i}", i, tmp_path)

        def reader():
            for i in range(100):
                try:
                    cache.get(f"key{i}", tmp_path)
                except Exception as e:
                    errors.append(e)

        threads = [threading.Thread(target=writer), threading.Thread(target=reader)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []

    def test_expensive_cache_misses_are_single_flight(self, tmp_path):
        """Concurrent page requests must share one catalog/graph rebuild."""
        from concurrent.futures import ThreadPoolExecutor
        import threading

        cache = WikiCache(max_age_seconds=60)
        calls = 0
        calls_lock = threading.Lock()
        start = threading.Barrier(8)

        def build():
            nonlocal calls
            with calls_lock:
                calls += 1
            time.sleep(0.03)
            return ["catalog"]

        def request():
            start.wait(timeout=2)
            return cache.get_or_compute("pages:main", tmp_path, build)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _index: request(), range(8)))

        assert results == [["catalog"]] * 8
        assert calls == 1


def test_cache_auto_invalidates_on_directory_mtime_change(tmp_path):
    cache = WikiCache(max_age_seconds=300)
    (tmp_path / "a.md").write_text("# A\n", encoding="utf-8")
    cache.set("pages:main", ["a"], tmp_path)
    assert cache.get("pages:main", tmp_path) == ["a"]

    # Adding a new file changes directory st_mtime_ns -> cache auto-invalidates without rglob
    time.sleep(0.01)
    (tmp_path / "b.md").write_text("# B\n", encoding="utf-8")
    assert cache.get("pages:main", tmp_path) is None


def test_invalidate_wiki_cache_clears_tag_store_and_all_snapshots(tmp_project):
    from services.cache import get_cache, invalidate_wiki_cache
    from services.tags import _load_tag_store, build_tag_index

    main_dir = tmp_project / "wikis" / "main"
    (main_dir / "page1.md").write_text("---\ntype: Concept\ntitle: P1\ntags: [alpha]\n---\n# P1\n", encoding="utf-8")
    idx = build_tag_index("main")
    assert "alpha" in idx
    assert "main" in _load_tag_store()

    invalidate_wiki_cache("main")
    assert "main" not in _load_tag_store()
    assert get_cache().get("tags:main", main_dir) is None
