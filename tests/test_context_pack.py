import asyncio

import pytest


def test_context_pack_is_bounded_and_keeps_source_provenance(tmp_path, monkeypatch):
    from services import magma_retrieval

    root = tmp_path / "main"
    root.mkdir()
    (root / "matrix-search.md").write_text(
        "---\ntype: Concept\ntitle: Matrix Search\ndescription: Persistent full-text retrieval.\n"
        "sources:\n  - id: source-1\n    title: Search manual\n    resource: https://example.test/search\n"
        "---\n# Matrix Search\n\nMatrix search ranks relevant wiki pages using BM25.\n\n"
        "## Unrelated\nA section with no query terms.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("core.config.wiki_path", lambda wiki, create=False: root)

    async def fake_search(query, wiki, num_results):
        return {"intent": "SEMANTIC", "results": [{
            "wiki": "main", "slug": "matrix-search", "title": "Matrix Search",
            "score": 0.02,
        }], "source": "matrix"}

    monkeypatch.setattr(magma_retrieval, "matrix_search", fake_search)
    monkeypatch.setattr(magma_retrieval, "adaptive_hybrid_retrieve", lambda *a, **k: pytest.fail("must not load graph retrieval"))
    packed = asyncio.run(magma_retrieval.pack_context_for_query(
        "main", "matrix search BM25", max_tokens=300,
    ))

    assert packed["used_tokens"] <= packed["max_tokens"] == 300
    assert packed["token_count_kind"] == "conservative_estimate_not_model_tokenizer"
    assert packed["pages"][0]["sources"][0]["resource"] == "https://example.test/search"
    assert "BM25" in packed["context_markdown"]
    assert "Unrelated" not in packed["context_markdown"]


def test_context_pack_rejects_empty_query():
    from services.magma_retrieval import pack_context_for_query

    with pytest.raises(ValueError, match="query must not be empty"):
        asyncio.run(pack_context_for_query("main", "  "))


def test_context_pack_clamps_budget_and_result_limits(tmp_path, monkeypatch):
    from services import magma_retrieval

    root = tmp_path / "main"
    root.mkdir()
    monkeypatch.setattr("core.config.wiki_path", lambda wiki, create=False: root)

    async def fake_search(query, wiki, num_results):
        assert num_results == 12
        return {"results": [], "source": "matrix"}

    monkeypatch.setattr(magma_retrieval, "matrix_search", fake_search)
    packed = asyncio.run(magma_retrieval.pack_context_for_query(
        "main", "empty result", max_tokens=50000, hops=99, limit=500,
    ))
    assert packed["max_tokens"] == 12000
    assert packed["used_tokens"] <= 12000
    assert packed["pages"] == []
    assert packed["graph_traversal"] == {
        "requested_hops": 3,
        "used_hops": 0,
        "reason": "Full-graph traversal is excluded from bounded context packing.",
    }


def test_context_pack_keeps_source_provenance_when_excerpt_exceeds_budget(tmp_path, monkeypatch):
    from services import magma_retrieval

    root = tmp_path / "main"
    root.mkdir()
    (root / "source-page.md").write_text(
        "---\ntype: Concept\ntitle: Source Page\ndescription: A source-backed page.\n"
        "sources:\n  - id: source-1\n    title: Primary Manual\n    resource: https://example.test/primary-manual\n"
        "---\n# Source Page\n\n" + ("matrix retrieval evidence " * 120),
        encoding="utf-8",
    )
    monkeypatch.setattr("core.config.wiki_path", lambda wiki, create=False: root)

    async def fake_search(query, wiki, num_results):
        return {"results": [{
            "wiki": "main", "slug": "source-page", "title": "Source Page", "score": 1,
        }], "source": "matrix"}

    monkeypatch.setattr(magma_retrieval, "matrix_search", fake_search)
    packed = asyncio.run(magma_retrieval.pack_context_for_query(
        "main", "matrix retrieval", max_tokens=160,
    ))

    assert packed["used_tokens"] <= packed["max_tokens"]
    assert "https://example.test/primary-manual" in packed["context_markdown"]
    assert packed["pages"][0]["sources"][0]["id"] == "source-1"
