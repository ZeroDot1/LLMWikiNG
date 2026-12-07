# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.analytics – Wiki-Analytik."""

import pytest


class TestGetWikiAnalytics:
    """Tests für get_wiki_analytics()."""

    def test_cached_analytics_skips_page_catalog_lookup(self, tmp_project, monkeypatch):
        from services import analytics
        from services.cache import WikiCache
        from services.wiki import wiki_path

        cache = WikiCache()
        expected = {"page_count": 17}
        cache.set("analytics:main", expected, wiki_path("main"))
        monkeypatch.setattr(analytics, "get_cache", lambda: cache)
        monkeypatch.setattr(
            analytics,
            "get_all_wiki_pages",
            lambda _wiki: (_ for _ in ()).throw(AssertionError("catalog should stay untouched on a cache hit")),
        )

        assert analytics.get_wiki_analytics("main") == expected

    def test_returns_all_keys(self, wiki_with_pages):
        from services.analytics import get_wiki_analytics
        result = get_wiki_analytics("main")
        expected_keys = {
            "page_count", "tagged_pages", "tag_coverage", "unique_tags",
            "link_count", "linked_pages", "isolated_pages", "type_counts",
            "hubs", "dead_ends", "top_tags", "bridges",
        }
        assert set(result.keys()) == expected_keys

    def test_reports_coverage_and_link_totals(self, wiki_with_pages):
        from services.analytics import get_wiki_analytics

        result = get_wiki_analytics("main")
        assert result["page_count"] == 4
        assert result["tagged_pages"] == 2
        assert result["tag_coverage"] == 50.0
        assert result["link_count"] == 4
        assert result["linked_pages"] == 3
        assert result["isolated_pages"] == 1
        assert sum(count for _, count in result["type_counts"]) == 4

    def test_counts_okf_wiki_links_and_aliases(self, tmp_project):
        from services.analytics import get_wiki_analytics

        root = tmp_project / "wikis" / "main"
        (root / "alpha.md").write_text(
            "---\ntype: Concept\ntitle: Alpha\n---\n# Alpha\n\n[[Beta Page|Readable label]]\n",
            encoding="utf-8",
        )
        (root / "beta-page.md").write_text(
            "---\ntype: Concept\ntitle: Beta\n---\n# Beta\n\n[[alpha]]\n",
            encoding="utf-8",
        )
        from services.cache import get_cache
        get_cache().clear()

        result = get_wiki_analytics("main")

        assert result["link_count"] == 2
        assert result["linked_pages"] == 2
        assert result["isolated_pages"] == 0

    def test_finds_hubs(self, wiki_with_pages):
        """Seiten die von vielen anderen verlinkt werden."""
        from services.analytics import get_wiki_analytics
        result = get_wiki_analytics("main")
        # Both python and rust link to each other
        hub_slugs = [h["slug"] for h in result["hubs"]]
        assert len(hub_slugs) > 0

    def test_finds_dead_ends(self, wiki_with_pages):
        """Seiten die keine outgoing Links haben."""
        from services.analytics import get_wiki_analytics
        result = get_wiki_analytics("main")
        # simple.md has no outgoing links (system pages like log.md are excluded)
        dead_slugs = [d["slug"] for d in result["dead_ends"]]
        assert "simple" in dead_slugs

    def test_finds_tags(self, wiki_with_pages):
        from services.analytics import get_wiki_analytics
        result = get_wiki_analytics("main")
        assert len(result["top_tags"]) > 0
        tag_names = [t[0] for t in result["top_tags"]]
        assert "programmierung" in tag_names

    def test_empty_wiki(self, tmp_project):
        from services.analytics import get_wiki_analytics
        result = get_wiki_analytics("main")
        assert result["hubs"] == []
        assert result["dead_ends"] == []
        assert result["top_tags"] == []
        assert result["bridges"] == []


class TestMcpAndMagmaStats:
    """Tests fuer MCP-Nutzungsstatistiken, MAGMA-Stats und Status-UI."""

    def test_mcp_usage_and_magma_stats_aggregation(self, wiki_with_pages):
        from services.analytics import get_magma_graph_stats, get_mcp_usage_stats
        from services.audit import log_action
        from services.quality import record_usage

        log_action(action="mcp_tool_call", details="MCP-Tool 'okf_search' aufgerufen", username="mcp-agent")
        log_action(action="mcp_tool_call", details="MCP-Tool 'okf_read_concept' aufgerufen", username="mcp-agent")
        record_usage("main", "python", "mcp")
        record_usage("main", "python", "web")
        record_usage("main", "rust", "api")

        mcp_stats = get_mcp_usage_stats("main")
        assert mcp_stats["total_calls"] >= 2
        assert mcp_stats["mcp_reads"] == 1
        assert mcp_stats["web_reads"] == 1
        assert mcp_stats["api_reads"] == 1
        assert any(t["tool"] == "okf_search" for t in mcp_stats["top_tools"])
        assert mcp_stats["top_pages"][0]["slug"] == "python"

        magma_stats = get_magma_graph_stats("main")
        assert magma_stats["nodes"] >= 2
        assert magma_stats["total_edges"] >= 1

    def test_api_mcp_stats_and_status_ui(self, client, sample_api_keys, auth_cookie, wiki_with_pages):
        from services.audit import log_action
        from services.status import invalidate_status_snapshot

        log_action(action="mcp_tool_call", details="MCP-Tool 'okf_graph' aufgerufen", username="mcp-agent")
        invalidate_status_snapshot("main")

        headers = {"X-API-Key": sample_api_keys[1]["raw_key"]}
        resp_mcp = client.get("/LLMWikiNG/api/v1/mcp/stats", headers=headers)
        assert resp_mcp.status_code == 200
        assert resp_mcp.json()["total_calls"] >= 1

        resp_wiki_stats = client.get("/LLMWikiNG/api/v1/wikis/main/stats", headers=headers)
        assert resp_wiki_stats.status_code == 200
        body = resp_wiki_stats.json()
        assert all(key in body for key in ("magma", "mcp", "usage", "analytics", "tags"))

        documented_stats = client.get("/LLMWikiNG/api/v1/stats?wiki=main", headers=headers)
        assert documented_stats.status_code == 200
        assert documented_stats.json()["analytics"]["page_count"] == 4

        client.cookies.update(auth_cookie)
        from services.status import get_status_snapshot
        get_status_snapshot("main")
        resp_ui = client.get("/LLMWikiNG/status", params={"wiki": "main"})
        assert resp_ui.status_code == 200
        assert "MCP-Nutzung" in resp_ui.text or "status.mcp_heading" in resp_ui.text
        assert "MAGMA Multi-Graph Statistiken" in resp_ui.text or "status.magma_heading" in resp_ui.text
        assert "status.scope_wiki" in resp_ui.text
        assert "status.insights_heading" in resp_ui.text

    def test_readiness_aggregates_all_wikis(self, tmp_project, monkeypatch):
        import time
        from services import status

        states = {
            "main": {"wiki": "main", "ready": True, "issues": 0, "changed_sources": 0},
            "python-docs": {"wiki": "python-docs", "ready": False, "issues": 3, "changed_sources": 1},
            "css-docs": {"wiki": "css-docs", "ready": True, "issues": 0, "changed_sources": 0},
        }
        monkeypatch.setattr(status, "_readiness_for_wiki", lambda slug: states[slug])
        monkeypatch.setattr(status, "usage_summary", lambda wiki="": {"total_reads": 12})

        wikis = [
            {"slug": slug, "name": slug.title()} for slug in states
        ]
        result = status.get_all_wikis_readiness(wikis)
        deadline = time.monotonic() + 2
        while result.get("last_checked") is None and time.monotonic() < deadline:
            time.sleep(0.005)
            result = status.get_all_wikis_readiness(wikis)

        assert result.get("last_checked") is not None
        assert result["ready"] is False
        assert result["wiki_count"] == 3
        assert result["issues"] == 3
        assert result["changed_sources"] == 1
        assert result["usage"]["total_reads"] == 12
        assert [(item["slug"], item["name"]) for item in result["attention_wikis"]] == [
            ("python-docs", "Python-Docs")
        ]

    def test_all_wiki_readiness_refresh_is_nonblocking_and_invalidation_keeps_status(self, tmp_project, monkeypatch):
        import threading
        import time
        from services import status

        wiki_slug = "readiness-background-regression"
        wikis = [{"slug": wiki_slug, "name": "Background Regression"}]
        started = threading.Event()
        release = threading.Event()
        calls = []

        def delayed_readiness(slug):
            calls.append(slug)
            started.set()
            release.wait(timeout=2)
            return {"wiki": slug, "ready": True, "issues": 0, "changed_sources": 0}

        monkeypatch.setattr(status, "_readiness_for_wiki", delayed_readiness)
        monkeypatch.setattr(status, "usage_summary", lambda wiki="": {"total_reads": 0})
        status.invalidate_status_snapshot(wiki_slug)

        before = time.perf_counter()
        initial = status.get_all_wikis_readiness(wikis)
        elapsed = time.perf_counter() - before
        try:
            assert elapsed < 0.1
            assert initial["wiki_count"] == 1
            assert initial["refreshing"] is True
            assert initial["last_checked"] is None
            assert started.wait(timeout=1)

            release.set()
            deadline = time.monotonic() + 2
            refreshed = status.get_all_wikis_readiness(wikis)
            while refreshed.get("last_checked") is None and time.monotonic() < deadline:
                time.sleep(0.005)
                refreshed = status.get_all_wikis_readiness(wikis)
            assert refreshed["ready"] is True
            assert refreshed["attention_wikis"] == []

            status.invalidate_status_snapshot(wiki_slug)
            stale = status.get_all_wikis_readiness(wikis)
            assert stale["ready"] is True
            assert stale["refreshing"] is True
            assert stale["last_checked"] is not None
        finally:
            release.set()

    def test_status_ui_snapshot_refresh_runs_in_background(self, tmp_project, monkeypatch):
        import threading
        import time
        from services import status

        wiki = "status-snapshot-background"
        started = threading.Event()
        release = threading.Event()
        status._snapshots.pop(wiki, None)
        status._status_snapshot_refreshing.discard(wiki)

        def delayed_snapshot(_slug):
            started.set()
            release.wait(timeout=2)
            return {
                "stats": {"page_count": 9, "word_count": 90, "raw_count": 2, "export_count": 1},
                "analytics": {}, "mcp_stats": {}, "magma_stats": {}, "sync_needed": True,
                "readiness": {"ready": False, "issues": 1, "changed_sources": 0, "usage": {}},
            }

        monkeypatch.setattr(status, "_build_status_snapshot", delayed_snapshot)
        before = time.perf_counter()
        initial = status.get_status_snapshot_for_ui(wiki)
        elapsed = time.perf_counter() - before
        try:
            assert elapsed < 0.1
            assert initial["snapshot_refreshing"] is True
            assert initial["snapshot_last_checked"] is None
            assert initial["stats"]["page_count"] == 0
            assert started.wait(timeout=1)

            release.set()
            deadline = time.monotonic() + 2
            refreshed = status.get_status_snapshot_for_ui(wiki)
            while refreshed.get("snapshot_last_checked") is None and time.monotonic() < deadline:
                time.sleep(0.005)
                refreshed = status.get_status_snapshot_for_ui(wiki)
            assert refreshed["stats"]["page_count"] == 9
            assert refreshed["sync_needed"] is True
        finally:
            release.set()

    def test_dashboard_snapshot_refresh_runs_in_background(self, tmp_project, monkeypatch):
        import threading
        import time
        from services import status

        wikis = [{"slug": "dashboard-snapshot-background", "name": "Background"}]
        default = wikis[0]["slug"]
        started = threading.Event()
        release = threading.Event()

        def delayed_snapshot(_wikis, _default):
            started.set()
            release.wait(timeout=2)
            return {
                "wiki_stats": [{"slug": default, "name": "Background", "stats": {"page_count": 7}}],
                "wiki_count": 1,
                "stats": {"page_count": 7, "word_count": 70, "raw_count": 3, "export_count": 2, "pending_count": 1},
                "recent_pages": [], "mcp_stats": {}, "magma_stats": {}, "wiki_analytics": {}, "recent_logs": [],
            }

        monkeypatch.setattr(status, "_build_dashboard_snapshot", delayed_snapshot)
        before = time.perf_counter()
        initial = status.get_dashboard_snapshot_for_ui(wikis, default)
        elapsed = time.perf_counter() - before
        try:
            assert elapsed < 0.1
            assert initial["dashboard_refreshing"] is True
            assert initial["dashboard_last_checked"] is None
            assert initial["wiki_count"] == 1
            assert initial["stats"]["page_count"] == 0
            assert started.wait(timeout=1)

            release.set()
            deadline = time.monotonic() + 2
            refreshed = status.get_dashboard_snapshot_for_ui(wikis, default)
            while refreshed.get("dashboard_last_checked") is None and time.monotonic() < deadline:
                time.sleep(0.005)
                refreshed = status.get_dashboard_snapshot_for_ui(wikis, default)
            assert refreshed["stats"]["page_count"] == 7
            assert refreshed["stats"]["raw_count"] == 3
        finally:
            release.set()

    def test_dashboard_snapshot_builder_keeps_full_statistics(self, wiki_with_pages):
        from services.status import _build_dashboard_snapshot

        result = _build_dashboard_snapshot([{"slug": "main", "name": "Main"}], "main")

        assert result["wiki_count"] == 1
        assert result["stats"]["page_count"] == 4
        assert result["stats"]["word_count"] > 0
        assert set(result) == {
            "wiki_stats", "wiki_count", "stats", "recent_pages", "mcp_stats",
            "magma_stats", "wiki_analytics", "recent_logs",
        }

    def test_multiline_yaml_tags_in_analytics_and_graph(self, tmp_project):
        from services.analytics import get_wiki_analytics
        from services.graph import build_graph_data

        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "alpha.md").write_text(
            "---\ntype: Concept\ntitle: Alpha\ntags:\n- magma\n- graph\n---\n# Alpha\n",
            encoding="utf-8",
        )
        (wiki_root / "beta.md").write_text(
            "---\ntype: Concept\ntitle: Beta\ntags:\n- magma\n---\n# Beta\n",
            encoding="utf-8",
        )

        analytics = get_wiki_analytics("main")
        top_tags = dict(analytics["top_tags"])
        assert top_tags.get("magma") == 2
        assert top_tags.get("graph") == 1

        graph = build_graph_data("main")
        node_groups = {n["id"]: n["group"] for n in graph["nodes"]}
        assert node_groups["alpha"] == "tag-magma"
        assert node_groups["beta"] == "tag-magma"
        assert any(
            e.get("relation") == "semantic" and {e["from"], e["to"]} == {"alpha", "beta"}
            for e in graph["edges"]
        )

    def test_mcp_stats_does_not_double_count_write_concept(self, tmp_project):
        from services.audit import log_action
        from services.analytics import get_mcp_usage_stats

        log_action(action="mcp_tool_call", details="MCP-Tool 'okf_write_concept' aufgerufen", username="mcp-agent")
        log_action(action="mcp_write_concept", details="Concept saved", username="mcp-agent")

        stats = get_mcp_usage_stats("main")
        assert stats["total_calls"] == 1
        assert stats["top_tools"] == [{"tool": "okf_write_concept", "count": 1}]

    def test_mcp_tool_ranking_aggregates_beyond_recent_log_window(self, tmp_project):
        from services.audit import log_action
        from services.analytics import get_mcp_usage_stats

        for _ in range(501):
            log_action(action="mcp_tool_call", details="MCP-Tool 'okf_search' called", username="agent")
        log_action(action="mcp_tool_call", details="MCP-Tool 'okf_read_concept' called", username="agent")
        log_action(action="mcp_write_concept", details="Concept saved", username="agent")

        stats = get_mcp_usage_stats("main")
        assert stats["total_calls"] == 502
        assert stats["top_tools"] == [
            {"tool": "okf_search", "count": 501},
            {"tool": "okf_read_concept", "count": 1},
        ]
        assert stats["top_tools_scope"] == "all_time"

    def test_recent_mcp_stats_do_not_count_entire_audit_table(self, tmp_project, monkeypatch):
        from services.audit import log_action
        from services.analytics import get_mcp_usage_stats

        for index in range(25):
            log_action(action="mcp_tool_call", details=f"MCP-Tool 'tool_{index}' called", username="agent")
        import services.audit as audit
        monkeypatch.setattr(audit, "get_logs", lambda **kwargs: (_ for _ in ()).throw(AssertionError("full log count used")))

        stats = get_mcp_usage_stats("main")
        assert len(stats["recent_calls"]) == 10
        assert stats["recent_calls"][0]["tool"] == "tool_24"

    def test_status_snapshot_marks_all_time_mcp_ranking(self, wiki_with_pages):
        from services.status import get_status_snapshot

        snapshot = get_status_snapshot("main")
        assert "total_calls" in snapshot["mcp_stats"]
        assert snapshot["mcp_stats"]["top_tools_scope"] == "all_time"


def test_health_snapshot_caches_lint_summary_and_can_be_invalidated(monkeypatch):
    from services import status

    status._health_snapshots.clear()
    calls = []
    monkeypatch.setattr(status, "run_lint", lambda wiki, **kwargs: calls.append(wiki) or {
        "concept_count": 14,
        "okf_format_issues": [{"errors": ["bad field"]}],
        "missing_type": [{}],
        "changed_sources": [{}],
        "missing": [{}],
        "broken_links": [],
        "issue_count": 3,
    })
    monkeypatch.setattr(status, "is_sync_needed", lambda wiki: False)

    first = status.get_wiki_health_snapshot("main")
    second = status.get_wiki_health_snapshot("main")

    assert first == second
    assert first == {
        "page_count": 14,
        "sync_needed": False,
        "okf_issues": 2,
        "changed_sources": 1,
        "broken_references": 1,
        "ready": False,
    }
    assert calls == ["main"]

    status.invalidate_status_snapshot("main")
    status.get_wiki_health_snapshot("main")
    assert calls == ["main", "main"]
