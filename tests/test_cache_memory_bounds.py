"""Tests for WikiCache LRU eviction and rate_limit memory bounds."""

from services import rate_limit
from services.cache import WikiCache


def test_wiki_cache_lru_eviction():
    cache = WikiCache(max_age_seconds=300, max_entries=5)
    for i in range(12):
        cache.set(f"k{i}", i, None)
    assert cache.stats()["entries"] == 5
    assert cache.get("k0", None) is None
    assert cache.get("k11", None) == 11


def test_rate_limit_bounded_tracked_ips(monkeypatch):
    monkeypatch.setattr(rate_limit, "MAX_TRACKED_IPS", 5)
    with rate_limit._failures_lock:
        rate_limit._failures.clear()
    for i in range(12):
        rate_limit.record_failure(f"10.0.0.{i}")
    with rate_limit._failures_lock:
        assert len(rate_limit._failures) <= 5
        rate_limit._failures.clear()
