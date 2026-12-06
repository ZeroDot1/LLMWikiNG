# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.backup – Backup und Restore."""

import tarfile
from pathlib import Path

import pytest


class TestBackupRestore:
    """Tests für create_backup_xz und restore_backup_xz."""

    def test_backup_uses_fast_xz_and_publishes_complete_archive(self, wiki_with_pages, monkeypatch):
        import services.backup as backup

        output = wiki_with_pages / "fast_backup.tar.xz"
        original_open = backup.tarfile.open
        observed = {}

        def checked_open(path, mode, **kwargs):
            observed["path"] = Path(path)
            observed["preset"] = kwargs.get("preset")
            return original_open(path, mode, **kwargs)

        monkeypatch.setattr(backup.tarfile, "open", checked_open)
        backup.create_backup_xz(output)

        assert observed["path"] != output
        assert observed["path"].name.endswith(".tmp")
        assert observed["preset"] == 1
        assert output.is_file()
        assert not observed["path"].exists()

    def test_create_backup(self, wiki_with_pages):
        from services.backup import create_backup_xz
        output = wiki_with_pages / "test_backup.tar.xz"
        result = create_backup_xz(output)
        assert result.exists()
        assert result.stat().st_size > 0

    def test_backup_contains_wikis(self, wiki_with_pages):
        from services.backup import create_backup_xz
        output = wiki_with_pages / "test_backup.tar.xz"
        create_backup_xz(output)
        with tarfile.open(output, "r:xz") as tar:
            names = tar.getnames()
            assert any("wikis" in n for n in names)

    def test_backup_contains_data(self, wiki_with_pages):
        from services.backup import create_backup_xz
        output = wiki_with_pages / "test_backup.tar.xz"
        create_backup_xz(output)
        with tarfile.open(output, "r:xz") as tar:
            names = tar.getnames()
            assert any("data" in n for n in names)

    def test_backup_contains_config(self, wiki_with_pages):
        from services.backup import create_backup_xz
        output = wiki_with_pages / "test_backup.tar.xz"
        create_backup_xz(output)
        with tarfile.open(output, "r:xz") as tar:
            names = tar.getnames()
            assert any("config.json" in n for n in names)

    def test_backup_includes_raw_dir(self, raw_files):
        from services.backup import create_backup_xz
        output = raw_files / "test_backup.tar.xz"
        create_backup_xz(output)
        with tarfile.open(output, "r:xz") as tar:
            names = tar.getnames()
            assert any("raw" in n for n in names)

    def test_restore_backup(self, tmp_project):
        from services.backup import create_backup_xz, restore_backup_xz
        # Create a wiki page
        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "test.md").write_text("# Test Page", encoding="utf-8")
        # Create backup
        output = tmp_project / "backup.tar.xz"
        create_backup_xz(output)
        # Remove the file
        (wiki_root / "test.md").unlink()
        assert not (wiki_root / "test.md").exists()
        # Restore
        restore_backup_xz(output)
        assert (wiki_root / "test.md").exists()
