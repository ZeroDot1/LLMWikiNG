# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.sync – Sync-Logik, Index, Logbuch."""

from datetime import datetime, timedelta

import pytest


class TestIsSyncNeeded:
    """Tests für is_sync_needed()."""

    def test_needs_sync_when_no_prior_sync(self, tmp_project):
        from services.sync import is_sync_needed
        assert is_sync_needed("main") is True

    def test_no_sync_when_clean(self, tmp_project):
        from services.sync import set_last_sync, is_sync_needed
        set_last_sync(datetime.now() + timedelta(seconds=10), "main")
        assert is_sync_needed("main") is False

    def test_clean_delta_cache_skips_page_content_hashing(self, tmp_project, monkeypatch):
        from services import sync

        wiki_root = tmp_project / "wikis" / "main"
        for number in range(120):
            (wiki_root / f"page-{number:03}.md").write_text(
                f"# Page {number}\n\n" + ("content " * 100), encoding="utf-8"
            )
        fingerprints, signatures = sync._compute_file_fingerprints("main")
        sync._save_sync_cache(
            {"fingerprints": fingerprints, "mtimes": signatures}, "main"
        )
        calls = 0
        original = sync._compute_blake2b_fingerprint

        def count_hashes(path):
            nonlocal calls
            calls += 1
            return original(path)

        monkeypatch.setattr(sync, "_compute_blake2b_fingerprint", count_hashes)

        assert sync.is_sync_needed("main") is False
        assert calls == 0

    def test_sync_needed_after_file_change(self, tmp_project):
        from services.sync import set_last_sync
        from datetime import datetime
        # Set sync time to the past
        set_last_sync(datetime.now() - timedelta(hours=1), "main")
        # Create a wiki file
        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "new.md").write_text("# New", encoding="utf-8")
        from services.sync import is_sync_needed
        assert is_sync_needed("main") is True

    def test_no_sync_for_nonexistent_wiki(self, tmp_project):
        from services.sync import set_last_sync
        set_last_sync(datetime.now() + timedelta(hours=1), "nonexistent")
        from services.sync import is_sync_needed
        assert is_sync_needed("nonexistent") is False


class TestRegenerateIndex:
    """Tests für regenerate_index()."""

    def test_creates_index_file(self, wiki_with_pages):
        from services.sync import regenerate_index
        result = regenerate_index("main")
        assert result is True
        wiki_root = wiki_with_pages / "wikis" / "main"
        assert (wiki_root / "index.md").exists()

    def test_index_contains_pages(self, wiki_with_pages):
        from services.sync import regenerate_index
        regenerate_index("main")
        wiki_root = wiki_with_pages / "wikis" / "main"
        content = (wiki_root / "index.md").read_text(encoding="utf-8")
        assert "Python" in content
        assert "Rust" in content

    def test_empty_wiki_index(self, tmp_project):
        from services.sync import regenerate_index
        regenerate_index("main")
        wiki_root = tmp_project / "wikis" / "main"
        content = (wiki_root / "index.md").read_text(encoding="utf-8")
        assert "Noch keine Seiten" in content

    def test_regeneration_preserves_bundle_frontmatter_exactly(self, tmp_project):
        from services.sync import regenerate_index

        wiki_root = tmp_project / "wikis" / "main"
        metadata = (
            '---\nokf_version: "0.2"\ntitle: Existing bundle\n'
            'description: Keep this bundle description.\nlicense: CC-BY-4.0\n'
            'x-owner: docs-team\n---'
        )
        (wiki_root / "index.md").write_text(f"{metadata}\n# Old contents\n", encoding="utf-8")

        assert regenerate_index("main") is True

        result = (wiki_root / "index.md").read_text(encoding="utf-8")
        assert result.startswith(metadata + "\n\n")
        assert "# Wiki-Index" in result
        assert "okf_version: \"0.3\"" not in result


class TestAppendOwfLog:
    """Tests für append_okf_log()."""

    def test_creates_log_file(self, tmp_project):
        from services.sync import append_okf_log
        append_okf_log("create", "Test-Seite", "Details", "main")
        log_path = tmp_project / "wikis" / "main" / "log.md"
        assert log_path.exists()
        content = log_path.read_text(encoding="utf-8")
        assert "Test-Seite" in content

    def test_appends_to_existing_log(self, wiki_with_pages):
        from services.sync import append_okf_log
        append_okf_log("update", "Eintrag 1", "Details 1", "main")
        append_okf_log("delete", "Eintrag 2", "Details 2", "main")
        log_path = wiki_with_pages / "wikis" / "main" / "log.md"
        content = log_path.read_text(encoding="utf-8")
        assert "Eintrag 1" in content
        assert "Eintrag 2" in content

    def test_log_action_types(self, tmp_project):
        from services.sync import append_okf_log
        append_okf_log("ingest", "Ingest-Seite", "", "main")
        log_path = tmp_project / "wikis" / "main" / "log.md"
        content = log_path.read_text(encoding="utf-8")
        assert "Creation" in content

    def test_reserved_log_has_no_frontmatter(self, tmp_project):
        from services.sync import append_okf_log
        append_okf_log("create", "Test", "", "main")
        log_path = tmp_project / "wikis" / "main" / "log.md"
        content = log_path.read_text(encoding="utf-8")
        assert not content.startswith("---")


class TestSyncStatus:
    """Tests für persistente Sync-Zeitstempel."""

    def test_set_and_get_last_sync(self, tmp_project):
        from services.sync import set_last_sync, get_last_sync
        now = datetime.now()
        set_last_sync(now, "main")
        last = get_last_sync("main")
        assert last is not None

    def test_get_last_sync_nonexistent(self, tmp_project):
        from services.sync import get_last_sync
        assert get_last_sync("main") is None

    def test_per_wiki_sync_times(self, tmp_project):
        from services.sync import set_last_sync, get_last_sync
        set_last_sync(datetime.now(), "wiki1")
        set_last_sync(datetime.now() - timedelta(hours=1), "wiki2")
        assert get_last_sync("wiki1") is not None
        assert get_last_sync("wiki2") is not None


def test_is_sync_needed_ignores_history_and_nested_paths_after_sync(tmp_project: Path):
    from core import config
    from services.sync import do_sync, is_sync_needed

    main_dir = tmp_project / "wikis" / "main"
    (main_dir / ".history" / "alpha").mkdir(parents=True, exist_ok=True)
    (main_dir / ".history" / "alpha" / "2026-01-01.md").write_text("# Old\n", encoding="utf-8")
    (main_dir / "sub").mkdir(parents=True, exist_ok=True)
    (main_dir / "sub" / "nested.md").write_text("# Nested\n\nContent.\n", encoding="utf-8")
    config.save_wiki_meta("main", "Main", "")

    res = do_sync("main", force=True)
    assert res["matrix"] is True
    assert res["index"] is True
    assert is_sync_needed("main") is False
    assert is_sync_needed("all") is False


def test_okf_log_keeps_newest_date_first(tmp_project, monkeypatch):
    from datetime import UTC, datetime as DateTime
    import services.sync as sync

    class FixedDateTime(DateTime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 6, tzinfo=UTC)

    monkeypatch.setattr(sync, "datetime", FixedDateTime)
    log_path = tmp_project / "wikis" / "main" / "log.md"
    log_path.write_text(
        '---\nokf_version: "0.2"\n---\n# Wiki activity log\n\n'
        "## 2026-12-05\n* **Update**: Older entry\n",
        encoding="utf-8",
    )

    sync.append_okf_log("create", "New entry", wiki="main")
    content = log_path.read_text(encoding="utf-8")
    assert not content.startswith("---")
    assert content.index("## 2026-12-06") < content.index("## 2026-12-05")
