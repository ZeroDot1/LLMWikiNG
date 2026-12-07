import threading
import time


def test_sync_badge_request_does_not_wait_for_filesystem_scan(monkeypatch):
    import web

    started = threading.Event()
    release = threading.Event()
    wiki = "test-web-nonblocking"

    def slow_check(slug):
        started.set()
        release.wait(timeout=2)
        return True

    monkeypatch.setattr(web, "is_sync_needed", slow_check)
    with web._sync_badge_lock:
        web._sync_badge_cache.pop(wiki, None)
        web._sync_badge_refreshing.discard(wiki)

    before = time.perf_counter()
    result = web._cached_sync_needed(wiki)
    elapsed = time.perf_counter() - before
    try:
        assert result is False
        assert elapsed < 0.1
        assert started.wait(timeout=1)
    finally:
        release.set()

    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        with web._sync_badge_lock:
            cached = web._sync_badge_cache.get(wiki)
        if cached and cached[1] is True:
            break
        time.sleep(0.005)

    assert cached is not None and cached[1] is True
