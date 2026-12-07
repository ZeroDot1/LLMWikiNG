# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.graph – Wissensgraph-Daten."""

import pytest


class TestBuildGraphData:
    """Tests für build_graph_data()."""

    def test_returns_nodes_and_edges(self, wiki_with_pages):
        from services.graph import build_graph_data
        data = build_graph_data("main")
        assert "nodes" in data
        assert "edges" in data
        assert isinstance(data["nodes"], list)
        assert isinstance(data["edges"], list)

    def test_nodes_contain_all_pages(self, wiki_with_pages):
        from services.graph import build_graph_data
        data = build_graph_data("main")
        node_ids = [n["id"] for n in data["nodes"]]
        assert "python" in node_ids
        assert "rust" in node_ids

    def test_edges_from_links(self, wiki_with_pages):
        from services.graph import build_graph_data
        data = build_graph_data("main")
        # python.md links to rust.md and vice versa
        edge_pairs = {(e["from"], e["to"]) for e in data["edges"]}
        assert ("python", "rust") in edge_pairs
        assert ("rust", "python") in edge_pairs

    def test_node_structure(self, wiki_with_pages):
        from services.graph import build_graph_data
        data = build_graph_data("main")
        for node in data["nodes"]:
            assert "id" in node
            assert "label" in node
            assert "group" in node
            assert "url" in node

    def test_empty_wiki(self, tmp_project):
        from services.graph import build_graph_data
        data = build_graph_data("main")
        assert data["nodes"] == []
        assert data["edges"] == []


class TestBuildGraphPaginated:
    """Tests für build_graph_data_paginated()."""

    def test_returns_paginated_data(self, wiki_with_pages):
        from services.graph import build_graph_data_paginated
        data = build_graph_data_paginated("main", page=0, page_size=2)
        assert "nodes" in data
        assert "total_nodes" in data
        assert "page" in data
        assert "total_pages" in data

    def test_page_size_limits_nodes(self, wiki_with_pages):
        from services.graph import build_graph_data_paginated
        data = build_graph_data_paginated("main", page=0, page_size=1)
        assert len(data["nodes"]) <= 1

    def test_total_pages_calculation(self, wiki_with_pages):
        from services.graph import build_graph_data_paginated
        full = build_graph_data_paginated("main", page=0, page_size=1000)
        total = full["total_nodes"]
        paginated = build_graph_data_paginated("main", page=0, page_size=2)
        assert paginated["total_pages"] == max(1, (total + 1) // 2)

    def test_page_bounds(self, wiki_with_pages):
        from services.graph import build_graph_data_paginated
        # Page beyond max should clamp to last page
        data = build_graph_data_paginated("main", page=9999, page_size=2)
        assert data["page"] >= 0


class TestGraphTDAAndWikiLinks:
    """Tests für Topologische Datenanalyse (Betti-0/1/2) und [[WikiLinks]]."""

    def test_empty_graph_tda(self):
        from services.graph import analyze_graph_tda

        tda = analyze_graph_tda(graph={"nodes": [], "edges": []})
        assert tda["nodes"] == 0
        assert tda["betti_0"] == 0
        assert tda["betti_1_graph"] == 0
        assert tda["betti_1_clique"] == 0
        assert tda["betti_2_clique"] == 0
        assert tda["triangles"] == 0
        assert tda["tetrahedra"] == 0
        assert tda["exact_homology"] is True
        assert tda["density"] == 0.0

    def test_graph_resolves_relative_links_in_nested_okf_concepts(self, tmp_project):
        from pathlib import Path
        from services.graph import build_graph_data

        root = Path(tmp_project) / "wikis" / "main"
        (root / "playbooks").mkdir(parents=True)
        (root / "tables").mkdir(parents=True)
        (root / "playbooks" / "incident.md").write_text(
            "---\ntype: Playbook\n---\nSee [orders](../tables/orders.md).\n", encoding="utf-8"
        )
        (root / "tables" / "orders.md").write_text(
            "---\ntype: Table\n---\n# Orders\n", encoding="utf-8"
        )

        graph = build_graph_data("main")

        assert ("playbooks/incident", "tables/orders") in {
            (edge["from"], edge["to"]) for edge in graph["edges"]
        }

    def test_graph_includes_okf_path_field_edges(self, tmp_project):
        from pathlib import Path
        from services.graph import build_graph_data

        root = Path(tmp_project) / "wikis" / "main"
        (root / "sources").mkdir(parents=True)
        (root / "references").mkdir(parents=True)
        (root / "sources" / "claim.md").write_text(
            "---\ntype: Claim\nsources:\n  - resource: ../references/report.md\n---\nClaim body.\n",
            encoding="utf-8",
        )
        (root / "references" / "report.md").write_text(
            "---\ntype: Report\n---\nSource body.\n", encoding="utf-8"
        )

        graph = build_graph_data("main")

        assert any(
            edge["from"] == "sources/claim" and edge["to"] == "references/report" and edge.get("path_field")
            for edge in graph["edges"]
        )

    def test_disconnected_and_ring_betti_numbers(self):
        from services.graph import analyze_graph_tda

        # 4-Zyklus (a-b-c-d-a) + 1 isolierter Knoten (e) -> betti_0=2, betti_1_graph=1, betti_1_clique=1
        nodes = [{"id": x} for x in ["a", "b", "c", "d", "e"]]
        edges = [
            {"from": "a", "to": "b"},
            {"from": "b", "to": "c"},
            {"from": "c", "to": "d"},
            {"from": "d", "to": "a"},
        ]
        tda = analyze_graph_tda(graph={"nodes": nodes, "edges": edges})
        assert tda["betti_0"] == 2
        assert tda["betti_1_graph"] == 1
        assert tda["betti_1_clique"] == 1
        assert tda["betti_2_clique"] == 0
        assert tda["isolated_nodes"] == ["e"]

    def test_triangle_closes_1_cycle_in_clique_complex(self):
        from services.graph import analyze_graph_tda

        nodes = [{"id": x} for x in ["a", "b", "c"]]
        edges = [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}, {"from": "c", "to": "a"}]
        tda = analyze_graph_tda(graph={"nodes": nodes, "edges": edges})
        assert tda["betti_0"] == 1
        assert tda["betti_1_graph"] == 1
        assert tda["betti_1_clique"] == 0
        assert tda["triangles"] == 1
        assert tda["density_percent"] == 100.0

    def test_octahedron_hollow_sphere_betti_2_and_cone_resolution(self):
        from services.graph import analyze_graph_tda

        # Oktaeder (3 gegenüberliegende Paare: (0,1), (2,3), (4,5)) -> Betti-2 = 1 Hohlkugel
        verts = ["n0", "n1", "n2", "n3", "n4", "n5"]
        edges = []
        for i in range(6):
            for j in range(i + 1, 6):
                if (i // 2) != (j // 2):
                    edges.append({"from": verts[i], "to": verts[j]})
        tda = analyze_graph_tda(graph={"nodes": [{"id": v} for v in verts], "edges": edges})
        assert tda["betti_0"] == 1
        assert tda["betti_1_clique"] == 0
        assert tda["betti_2_clique"] == 1
        assert sorted(tda["hollow_sphere_nodes"]) == verts

        # Kegel-Zentrum (Brückenseite) mit allen 6 Randknoten verbinden -> Betti-2 = 0
        verts_filled = verts + ["bridge"]
        edges_filled = edges + [{"from": "bridge", "to": v} for v in verts]
        tda_filled = analyze_graph_tda(
            graph={"nodes": [{"id": v} for v in verts_filled], "edges": edges_filled}
        )
        assert tda_filled["betti_2_clique"] == 0
        assert tda_filled["hollow_sphere_nodes"] == []

    def test_dense_graph_skips_unbounded_clique_homology(self):
        from services.graph import analyze_graph_tda

        # 18-clique has over 2,000 tetrahedra, but remains below the old node/edge limits.
        vertices = [f"n{i}" for i in range(18)]
        edges = [
            {"from": vertices[i], "to": vertices[j]}
            for i in range(len(vertices))
            for j in range(i + 1, len(vertices))
        ]
        tda = analyze_graph_tda(graph={"nodes": [{"id": v} for v in vertices], "edges": edges})

        assert tda["betti_0"] == 1
        assert tda["betti_1_graph"] == len(edges) - len(vertices) + 1
        assert tda["exact_homology"] is False
        assert tda["betti_1_clique"] is None
        assert tda["betti_2_clique"] is None
        assert tda["triangles"] is None
        assert tda["tetrahedra"] is None

    def test_wikilink_edges_extracted(self, tmp_project):
        from core.config import wiki_path
        from services.graph import build_graph_data

        root = wiki_path("main")
        (root / "alpha.md").write_text("---\ntype: Concept\ntitle: Alpha\n---\nSiehe [[beta]] und [[gamma|Gamma-Text]].\n", encoding="utf-8")
        (root / "beta.md").write_text("---\ntype: Concept\ntitle: Beta\n---\nText.\n", encoding="utf-8")
        (root / "gamma.md").write_text("---\ntype: Concept\ntitle: Gamma\n---\nText.\n", encoding="utf-8")

        data = build_graph_data("main")
        pairs = {(e["from"], e["to"]) for e in data["edges"]}
        assert ("alpha", "beta") in pairs
        assert ("alpha", "gamma") in pairs

    def test_title_matcher_preserves_case_and_word_boundaries(self):
        from services.graph import _build_title_matcher, _find_title_mentions

        matcher = _build_title_matcher([
            {"slug": "python", "title": "Python"},
            {"slug": "python-tools", "title": "Python Tools"},
            {"slug": "tools", "title": "Tools"},
        ])
        assert set(_find_title_mentions("PYTHON tools, but not pythonic", matcher)) == {
            "python", "python-tools", "tools",
        }

    def test_tag_semantic_edges_are_preserved(self, tmp_project):
        from core.config import wiki_path
        from services.graph import _build_graph_uncached

        root = wiki_path("main")
        (root / "alpha.md").write_text("---\ntype: Concept\ntitle: Alpha\ntags: [shared]\n---\n# Alpha\n", encoding="utf-8")
        (root / "beta.md").write_text("---\ntype: Concept\ntitle: Beta\ntags: [shared]\n---\n# Beta\n", encoding="utf-8")

        data = _build_graph_uncached("main")
        semantic = [edge for edge in data["edges"] if edge.get("relation") == "semantic"]
        assert semantic == [{
            "from": "alpha", "to": "beta", "relation": "semantic",
            "color": "#a0c0f0", "dashes": True, "title": "Gemeinsame Tags: shared",
        }]
