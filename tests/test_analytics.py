# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.analytics – Wiki-Analytik."""

from __future__ import annotations

import pytest


class TestGetWikiAnalytics:
    """Tests für get_wiki_analytics()."""

    def test_returns_all_keys(self, wiki_with_pages):
        from services.analytics import get_wiki_analytics
        result = get_wiki_analytics("main")
        expected_keys = {"hubs", "dead_ends", "top_tags", "bridges"}
        assert set(result.keys()) == expected_keys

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
        assert "magma" in body and "mcp" in body and "usage" in body

        client.cookies.update(auth_cookie)
        resp_ui = client.get("/LLMWikiNG/status", params={"wiki": "main"})
        assert resp_ui.status_code == 200
        assert "MCP-Nutzung" in resp_ui.text or "status.mcp_heading" in resp_ui.text
        assert "MAGMA Multi-Graph Statistiken" in resp_ui.text or "status.magma_heading" in resp_ui.text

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
