"""Tests for thread-safe server backup operations under Python 3.15t."""

from services import backup


def test_backup_rejects_non_tar_xz_and_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(backup, "PROJECT_ROOT", tmp_path)
    assert backup.get_backup_filepath("../../etc/passwd") is None
    assert backup.get_backup_filepath("notes.txt") is None
    assert backup.delete_server_backup("../../evil.tar.xz") is False


def test_backup_list_empty_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(backup, "PROJECT_ROOT", tmp_path)
    assert backup.list_server_backups() == []
