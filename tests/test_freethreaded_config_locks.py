"""Concurrency tests for free-threaded Python 3.15 config locks."""

from concurrent.futures import ThreadPoolExecutor
import sys

from services import ai_config, email_sender


def test_ai_config_concurrent_read_write(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_config, "ai_config_path", lambda: tmp_path / "ai.config.json")
    assert sys._is_gil_enabled() is False

    def worker(i: int) -> bool:
        ok = ai_config.save_ai_config({"ollama_model": f"model-{i}"})
        cfg = ai_config.load_ai_config()
        return ok and "ollama_model" in cfg

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(worker, range(16)))
    assert all(results)


def test_smtp_config_concurrent_read_write(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.json"
    monkeypatch.setattr(email_sender, "CONFIG_FILE", cfg_file)

    def worker(i: int) -> bool:
        ok = email_sender.save_smtp_config({"smtp_port": 587 + (i % 3)})
        cfg = email_sender.load_smtp_config()
        return ok and "smtp_port" in cfg

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(worker, range(16)))
    assert all(results)
