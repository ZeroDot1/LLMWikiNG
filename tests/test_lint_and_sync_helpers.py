"""Unit tests for lint health score and incremental sync mtime helper."""

from services.lint import compute_lint_health_score
from services.sync import is_sync_needed


def test_compute_lint_health_score():
    assert compute_lint_health_score({}) == 100
    score = compute_lint_health_score({
        "broken_links": ["a", "b"],
        "orphan_pages": ["c"],
        "pages_without_sources": ["d"],
    })
    assert score == 100 - (2 * 5 + 1 * 3 + 1 * 4)


def test_is_sync_needed():
    assert is_sync_needed(100, None) is True
    assert is_sync_needed(200, 100) is True
    assert is_sync_needed(100, 100) is False
