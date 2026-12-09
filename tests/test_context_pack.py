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

    async def fake_retrieve(query, wiki, limit, hops):
        return {"intent": "SEMANTIC", "results": [{
            "wiki": "main", "slug": "matrix-search", "title": "Matrix Search",
            "rrf_score": 0.02,
        }], "neighbors": []}

    monkeypatch.setattr(magma_retrieval, "adaptive_hybrid_retrieve", fake_retrieve)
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

    async def fake_retrieve(query, wiki, limit, hops):
        assert limit == 12
        assert hops == 3
        return {"intent": "SEMANTIC", "results": [], "neighbors": []}

    monkeypatch.setattr(magma_retrieval, "adaptive_hybrid_retrieve", fake_retrieve)
    packed = asyncio.run(magma_retrieval.pack_context_for_query(
        "main", "empty result", max_tokens=50000, hops=99, limit=500,
    ))
    assert packed["max_tokens"] == 12000
    assert packed["used_tokens"] <= 12000
    assert packed["pages"] == []
