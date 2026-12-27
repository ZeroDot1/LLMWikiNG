"""Tests for graph connectivity metrics in lint, wiki stats, and briefings (Issue #7)."""

import sys


def test_compute_graph_connectivity_empty():
    from services.lint import compute_graph_connectivity

    assert sys._is_gil_enabled() is False
    res = compute_graph_connectivity(set(), [])
    assert res == {
        "components_count": 0,
        "giant_component_size": 0,
        "giant_component_pct": 0.0,
        "orphan_pct": 0.0,
    }


def test_compute_graph_connectivity_clusters_and_orphans():
    from services.lint import compute_graph_connectivity

    slugs = {"a", "b", "c", "d", "e", "orphan"}
    edges = [("a", "b"), ("b", "c"), ("d", "e")]
    res = compute_graph_connectivity(slugs, edges)
    assert res["components_count"] == 3
    assert res["giant_component_size"] == 3
    assert res["giant_component_pct"] == 50.0
    assert res["orphan_pct"] == 16.7


def test_run_lint_includes_connectivity_metrics(wiki_with_pages):
    from services.lint import get_wiki_connectivity, run_lint

    report = run_lint("main")
    for key in ("components_count", "giant_component_size", "giant_component_pct", "orphan_pct"):
        assert key in report
    conn = get_wiki_connectivity("main")
    assert report["components_count"] == conn["components_count"]
    assert report["giant_component_size"] == conn["giant_component_size"]


def test_run_lint_tracks_connectivity_delta_and_rest_stats(client, sample_api_keys, wiki_with_pages):
    from services.lint import run_lint

    first = run_lint("main")
    assert "giant_component_delta_pp" not in first["connectivity"]
    second = run_lint("main")
    assert second["connectivity"]["giant_component_delta_pp"] == 0.0
    assert second["connectivity"]["orphan_delta_pp"] == 0.0

    resp = client.get(
        "/LLMWikiNG/api/v1/wikis/main/stats",
        headers={"X-API-Key": sample_api_keys[1]["raw_key"]},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "giant_component_pct" in data
    assert "orphan_pct" in data
    assert "components_count" in data
