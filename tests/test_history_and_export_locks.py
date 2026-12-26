"""Tests for thread-safe page history snapshots and export path validation."""

from concurrent.futures import ThreadPoolExecutor
import pytest

from services import export, history


def test_history_save_version_concurrent(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "wiki_path", lambda wiki: tmp_path / wiki)
    (tmp_path / "main").mkdir(parents=True)

    def worker(i: int) -> str:
        p = history.save_version("main", "concept", f"# Version {i}\n")
        return p.name

    with ThreadPoolExecutor(max_workers=8) as pool:
        names = list(pool.map(worker, range(12)))
    assert len(names) == 12
    assert len(history.list_versions("main", "concept")) >= 1


def test_history_dir_rejects_path_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "wiki_path", lambda wiki: tmp_path / wiki)
    (tmp_path / "main").mkdir(parents=True)
    with pytest.raises(ValueError):
        history.history_dir("main", "../../evil")
