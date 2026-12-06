# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.search – Lokale Volltextsuche."""

import pytest


class TestLocalSearch:
    """Tests für local_search()."""

    def test_tag_filters_are_combined_with_and(self, wiki_with_pages):
        from services.search import local_search

        result = local_search("tag:programmierung tag:system", "main")
        assert [item["slug"] for item in result["results"]] == ["rust"]
        assert local_search("tag:system nonexistentterm", "main")["results"] == []

    def test_search_does_not_create_unknown_wiki(self, tmp_project):
        from services.search import local_search

        assert local_search("query", "unknown,also-unknown")["results"] == []
        assert not (tmp_project / "wikis/unknown").exists()
        assert not (tmp_project / "wikis/also-unknown").exists()

    def test_finds_page_by_content(self, wiki_with_pages):
        from services.search import local_search
        result = local_search("interpreted", "main")
        assert len(result["results"]) > 0
        assert result["results"][0]["slug"] == "python"

    def test_search_cache_invalidates_when_page_changes(self, wiki_with_pages):
        from services.search import local_search

        page = wiki_with_pages / "wikis" / "main" / "python.md"
        assert local_search("interpreted", "main")["results"]
        page.write_text(
            "---\ntype: Concept\ntitle: Python Programmiersprache\ntags: [programmierung]\n---\n# Python Programmiersprache\n\nFreshness sentinel.\n",
            encoding="utf-8",
        )

        assert local_search("freshness sentinel", "main")["results"]

    def test_finds_page_by_title(self, wiki_with_pages):
        from services.search import local_search
        result = local_search("Rust Programmiersprache", "main")
        assert len(result["results"]) > 0

    def test_no_results(self, wiki_with_pages):
        from services.search import local_search
        result = local_search("xyznonexistent", "main")
        assert result["results"] == []
        assert result["error"] is None

    def test_empty_query(self, wiki_with_pages):
        from services.search import local_search
        result = local_search("", "main")
        # Ein leerer String wird in jedem Inhalt gefunden ("in" Operator
        # liefert True für "" in "beliebiger Text"), daher Treffer.
        # Wichtig: Es soll nicht abstürzen.
        assert isinstance(result["results"], list)

    def test_case_insensitive(self, wiki_with_pages):
        from services.search import local_search
        result = local_search("PYTHON", "main")
        assert len(result["results"]) > 0

    def test_results_sorted_by_score(self, wiki_with_pages):
        from services.search import local_search
        result = local_search("python", "main")
        if len(result["results"]) > 1:
            for i in range(len(result["results"]) - 1):
                assert result["results"][i]["score"] >= result["results"][i + 1]["score"]

    def test_result_has_required_fields(self, wiki_with_pages):
        from services.search import local_search
        result = local_search("python", "main")
        assert len(result["results"]) > 0
        r = result["results"][0]
        for field in ("title", "slug", "path", "wiki", "url", "snippet", "score"):
            assert field in r

    def test_search_includes_raw_files(self, raw_files):
        from services.search import local_search
        result = local_search("Testdokument", "main")
        # Raw files should be searched
        assert len(result["results"]) > 0

    def test_title_match_gets_higher_score(self, wiki_with_pages):
        """Seiten mit Treffer im Titel sollten höhere Scores haben."""
        from services.search import local_search
        result = local_search("Programmiersprache", "main")
        # Both python and rust have this in their title
        assert len(result["results"]) >= 2
        for r in result["results"]:
            assert r["score"] >= 10  # Title bonus is 10

    def test_matrix_search_quotes_fts5_reserved_operators(self, tmp_project):
        """Reservierte FTS5-Operatoren (NOT, AND, OR, NEAR) dürfen keine Syntaxfehler auslösen."""
        import asyncio
        from services.matrix_indexer import MatrixIndexer
        from services.matrix_searcher import MatrixSearcher

        async def _run():
            idx = MatrixIndexer(data_root=tmp_project / "data" / "matrix")
            await idx.start()
            try:
                idx.index_document("main", "fts-test", "FTS Test", "This is NOT an OR AND NEAR test.")
                await idx._write_queue.join()
            finally:
                await idx.stop()

            searcher = MatrixSearcher(data_root=tmp_project / "data" / "matrix")
            for q in ("NOT", "AND", "OR", "NEAR", "SGB OR"):
                res = await searcher.search(["main"], q, limit=10)
                assert isinstance(res["results"], list)
            res_not = await searcher.search(["main"], "NOT", limit=10)
            assert len(res_not["results"]) == 1

        asyncio.run(_run())
