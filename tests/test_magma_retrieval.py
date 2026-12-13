# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests fuer MAGMA-inspiriertes Multi-Graph-Retrieval und Graph-Views."""

from pathlib import Path
import pytest

from core import config
from services.cache import get_cache
from services.graph import build_multi_graph
from services.magma_retrieval import (
    adaptive_graph_retrieve,
    classify_query_intent,
    extract_temporal_window,
    get_page_magma_relations,
    rrf_fuse,
    synthesize_magma_context,
)


@pytest.fixture
def magma_wiki(tmp_project: Path):
    main_dir = tmp_project / "wikis" / "main"
    main_dir.mkdir(parents=True, exist_ok=True)
    (main_dir / "index.md").write_text("# Main\n", encoding="utf-8")
    config.save_wiki_meta("main", "Main", "")
    get_cache().clear()

    (main_dir / "ursache-stromausfall.md").write_text(
        "---\n"
        "type: Concept\n"
        "title: Ursache Stromausfall\n"
        "tags: [infrastruktur, energie]\n"
        "timestamp: 2026-01-10T10:00:00Z\n"
        "event_time: 2026-01-10T10:00:00Z\n"
        "relations:\n"
        "  - type: causal\n"
        "    target: notstrom-aktivierung\n"
        "---\n"
        "# Ursache Stromausfall\n\n"
        "Ein Transformatorfehler fuehrte zum Ausfall. "
        "Dies causes [Notstrom-Aktivierung](./notstrom-aktivierung.md).\n",
        encoding="utf-8",
    )
    (main_dir / "notstrom-aktivierung.md").write_text(
        "---\n"
        "type: Playbook\n"
        "title: Notstrom Aktivierung\n"
        "tags: [notfall]\n"
        "timestamp: 2026-01-12T12:00:00Z\n"
        "event_time: 2026-01-12T12:00:00Z\n"
        "---\n"
        "# Notstrom Aktivierung\n\n"
        "Ablauf fuer die Aktivierung des Generators. "
        "Siehe auch [Wartungsplan](./wartungsplan.md).\n",
        encoding="utf-8",
    )
    (main_dir / "wartungsplan.md").write_text(
        "---\n"
        "type: Reference\n"
        "title: Wartungsplan\n"
        "tags: [infrastruktur]\n"
        "timestamp: 2026-01-15T08:00:00Z\n"
        "event_time: 2026-01-15T08:00:00Z\n"
        "---\n"
        "# Wartungsplan\n\n"
        "Regelmaessige Pruefung der Anlagen.\n",
        encoding="utf-8",
    )
    return main_dir


def test_classify_query_intent():
    intent_why, w_why = classify_query_intent("Warum fiel der Strom aus?")
    assert intent_why == "WHY"
    assert w_why["causal"] > w_why["semantic"]

    intent_when, w_when = classify_query_intent("Wann wurde das Protokoll aktualisiert?")
    assert intent_when == "WHEN"
    assert w_when["temporal"] > w_when["causal"]

    intent_ent, w_ent = classify_query_intent("Welche Seite verknuepft den Generator?")
    assert intent_ent == "ENTITY"
    assert w_ent["entity"] > w_ent["temporal"]

    intent_sem, _ = classify_query_intent("Transformator")
    assert intent_sem == "SEMANTIC"


def test_rrf_fuse_merges_and_ranks():
    list_a = [{"slug": "a", "title": "A"}, {"slug": "b", "title": "B"}]
    list_b = [{"slug": "b", "title": "B", "extra": 1}, {"slug": "c", "title": "C"}]
    fused = rrf_fuse([list_a, list_b], key="slug", k=60)
    assert fused[0]["slug"] == "b"
    assert fused[0]["extra"] == 1
    assert {item["slug"] for item in fused} == {"a", "b", "c"}


def test_build_multi_graph_partitions_four_views(magma_wiki):
    mg = build_multi_graph("main")
    views = mg["views"]
    assert len(views["causal"]) >= 1
    assert len(views["entity"]) >= 1
    assert len(views["semantic"]) >= 1
    assert len(views["temporal"]) == 2
    assert views["temporal"][0]["from"] == "ursache-stromausfall"
    assert views["temporal"][0]["to"] == "notstrom-aktivierung"
    node_types = {n["id"]: n["type"] for n in mg["nodes"]}
    assert node_types["ursache-stromausfall"] == "concept"
    assert node_types["notstrom-aktivierung"] == "playbook"


def test_page_update_timestamps_do_not_create_event_relations(magma_wiki):
    (magma_wiki / "ursache-stromausfall.md").write_text(
        "---\ntype: Concept\ntitle: Ursache\ntimestamp: 2026-01-10T10:00:00Z\n---\n# Ursache\n",
        encoding="utf-8",
    )
    (magma_wiki / "notstrom-aktivierung.md").write_text(
        "---\ntype: Concept\ntitle: Aktivierung\nupdated: 2026-01-12T10:00:00Z\n---\n# Aktivierung\n",
        encoding="utf-8",
    )
    get_cache().clear()

    graph = build_multi_graph("main")
    assert graph["views"]["temporal"] == []


def test_causal_words_do_not_infer_causal_relations(magma_wiki):
    (magma_wiki / "ursache-stromausfall.md").write_text(
        "---\ntype: Concept\ntitle: Ursache\ntags: [infrastruktur]\n---\n"
        "# Ursache\n\nThis link is relevant because [the generator](./notstrom-aktivierung.md) exists.\n",
        encoding="utf-8",
    )
    get_cache().clear()

    graph = build_multi_graph("main")
    edge = next(edge for edge in graph["views"]["entity"] if edge["from"] == "ursache-stromausfall")
    assert edge["to"] == "notstrom-aktivierung"
    assert not any(edge["from"] == "ursache-stromausfall" for edge in graph["views"]["causal"])


def test_adaptive_graph_retrieve_finds_causal_neighbors(magma_wiki):
    res = adaptive_graph_retrieve("Warum Transformatorfehler", wiki="main", limit=5)
    assert res["intent"] == "WHY"
    slugs = [r["slug"] for r in res["results"]]
    assert "ursache-stromausfall" in slugs
    assert "notstrom-aktivierung" in slugs


def test_adaptive_graph_retrieve_when_orders_chronologically(magma_wiki):
    res = adaptive_graph_retrieve("Wann Generator Transformatorfehler", wiki="main", limit=5)
    assert res["intent"] == "WHEN"
    timestamps = [r.get("event_time", "") for r in res["results"] if r.get("event_time")]
    assert timestamps == sorted(timestamps)


def test_adaptive_graph_retrieve_multi_hop_and_cross_wiki(magma_wiki, tmp_project: Path):
    res = adaptive_graph_retrieve("Warum Transformatorfehler", wiki="main", limit=10, hops=2)
    slugs = [r["slug"] for r in res["results"]]
    assert "wartungsplan" in slugs

    second_wiki = tmp_project / "wikis" / "alpha"
    second_wiki.mkdir(parents=True, exist_ok=True)
    config.save_wiki_meta("main", "Main", "")
    config.save_wiki_meta("alpha", "Alpha", "")
    (magma_wiki / "index.md").write_text("# Main\n", encoding="utf-8")
    (second_wiki / "index.md").write_text("# Alpha\n", encoding="utf-8")
    (second_wiki / "alpha-note.md").write_text(
        "---\ntype: Concept\ntitle: Alpha Note\ntags: [infrastruktur]\n---\n# Alpha Note\n\nTransformatorfehler Detail.\n",
        encoding="utf-8",
    )
    get_cache().clear()

    res_all = adaptive_graph_retrieve("Transformatorfehler", wiki="all", limit=10, hops=2)
    assert any(r.get("wiki") == "alpha" and r.get("slug") == "alpha-note" for r in res_all["results"])
    assert any(r.get("wiki") == "main" and r.get("slug") == "notstrom-aktivierung" for r in res_all["results"])


def test_api_graph_multi_and_search_magma(client, sample_api_keys, magma_wiki):
    headers = {"X-API-Key": sample_api_keys[1]["raw_key"]}
    resp_graph = client.get("/LLMWikiNG/api/v1/wikis/main/graph/multi", headers=headers)
    assert resp_graph.status_code == 200
    data_graph = resp_graph.json()
    assert "views" in data_graph
    assert set(data_graph["views"].keys()) == {"temporal", "causal", "entity", "semantic"}

    resp_search = client.get(
        "/LLMWikiNG/api/v1/search",
        params={"q": "Warum Transformatorfehler", "wiki": "main", "magma": "true"},
        headers=headers,
    )
    assert resp_search.status_code == 200
    data_search = resp_search.json()
    assert "magma" in data_search
    assert data_search["magma"]["intent"] == "WHY"


def test_webui_search_and_graph_render_magma(client, auth_cookie, magma_wiki):
    client.cookies.update(auth_cookie)
    resp_search = client.get(
        "/LLMWikiNG/search",
        params={"q": "Warum Transformatorfehler", "wiki": "main"},
    )
    assert resp_search.status_code == 200
    assert "MAGMA: WHY" not in resp_search.text
    assert 'name="magma"' in resp_search.text

    graph_search = client.get(
        "/LLMWikiNG/search",
        params={"q": "Warum Transformatorfehler", "wiki": "main", "magma": "1"},
    )
    assert graph_search.status_code == 200
    assert "MAGMA: WHY" in graph_search.text
    assert any(
        marker in graph_search.text
        for marker in ("MAGMA-Multi-Graph-Kontext", "MAGMA Multi-Graph Context", "search.magma_context")
    )

    resp_graph = client.get("/LLMWikiNG/graph", params={"wiki": "main"})
    assert resp_graph.status_code == 200
    assert 'data-relation="causal"' in resp_graph.text
    assert 'data-relation="temporal"' in resp_graph.text


def test_webui_index_results_offer_separate_bounded_context(client, auth_cookie, magma_wiki, monkeypatch):
    import api.routes.pages as pages
    client.cookies.update(auth_cookie)

    async def fake_matrix_search(query, wiki, num_results):
        return {"results": [{
            "title": "Ursache Stromausfall", "slug": "ursache-stromausfall",
            "wiki": "main", "url": "/LLMWikiNG/wiki/main/ursache-stromausfall",
            "path": "wikis/main/ursache-stromausfall.md", "snippet": "Transformatorfehler",
            "score": 1.0, "tags": [],
        }], "search_time_ms": 2, "shards_queried": 1}

    monkeypatch.setattr(pages, "matrix_search", fake_matrix_search)
    response = client.get("/LLMWikiNG/search", params={"q": "Transformatorfehler", "wiki": "main"})
    assert response.status_code == 200
    assert "data-context-pack-load" in response.text
    assert "MAGMA Multi-Graph Kontext" not in response.text
    assert 'name="magma"' in response.text

def test_temporal_window_relations_and_synthesis(magma_wiki):
    win = extract_temporal_window("Was passierte 2026?")
    assert win == ("2026-01-01T00:00:00Z", "2026-12-31T23:59:59Z")

    rels = get_page_magma_relations("main", "ursache-stromausfall")
    assert "causal" in rels
    assert any(item["slug"] == "notstrom-aktivierung" for item in rels["causal"])

    res = adaptive_graph_retrieve("Wann 2026 Transformatorfehler", wiki="main", limit=5)
    assert res["temporal_window"] == ("2026-01-01T00:00:00Z", "2026-12-31T23:59:59Z")
    ctx = synthesize_magma_context("Wann 2026 Transformatorfehler", res)
    assert "Intent: WHEN" in ctx
    assert "Temporal Window:" in ctx


def test_wiki_all_aggregates_and_does_not_create_dummy_dir(client, auth_cookie, magma_wiki, tmp_project: Path):
    client.cookies.update(auth_cookie)
    resp_all = client.get("/LLMWikiNG/wiki/all/")
    assert resp_all.status_code == 200
    assert "MAGMA Multi-Graph-Sichten" in resp_all.text or "all_wikis.views_heading" in resp_all.text
    assert "Ursache Stromausfall" in resp_all.text
    assert "Notstrom Aktivierung" in resp_all.text
    assert not (tmp_project / "wikis" / "all").exists()

    resp_all_page = client.get("/LLMWikiNG/wiki/all/ursache-stromausfall")
    assert resp_all_page.status_code == 200
    assert (
        'id="magma-page-relations"' in resp_all_page.text
        and ("MAGMA Multi-Graph Relationen" in resp_all_page.text
             or "page.magma_relations_heading" in resp_all_page.text)
    )

    # Dummy wikis/all folder should be ignored if present
    (tmp_project / "wikis" / "all").mkdir(parents=True, exist_ok=True)
    assert all(w["slug"] != "all" for w in config.list_wikis())


def test_latent_entity_links_and_api_graph_magma(client, sample_api_keys, auth_cookie, magma_wiki):
    # wartungsplan mentions "Notstrom Aktivierung" in prose -> latent entity link
    (magma_wiki / "wartungsplan.md").write_text(
        "---\ntype: Reference\ntitle: Wartungsplan\ntags: [infrastruktur]\ntimestamp: 2026-01-15T08:00:00Z\n---\n"
        "# Wartungsplan\n\nRegelmaessige Pruefung fuer Notstrom Aktivierung.\n",
        encoding="utf-8",
    )
    get_cache().clear()
    mg = build_multi_graph("main")
    assert any(
        e.get("from") == "wartungsplan" and e.get("to") == "notstrom-aktivierung" and e.get("latent") is True
        for e in mg["views"]["entity"]
    )

    headers = {"X-API-Key": sample_api_keys[1]["raw_key"]}
    resp = client.get(
        "/LLMWikiNG/api/v1/wikis/main/graph/magma",
        params={"q": "Warum Transformatorfehler"},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["intent"] == "WHY"
    assert "ursache-stromausfall" in data["subgraph_node_ids"]
    assert "synthesized_context" in data and "Intent: WHY" in data["synthesized_context"]

    client.cookies.update(auth_cookie)
    resp_ui = client.get("/LLMWikiNG/graph", params={"wiki": "main"})
    assert resp_ui.status_code == 200
    assert 'id="graph-magma-query"' in resp_ui.text

    # Linking to system page index.md must not be flagged as an orphaned link
    (magma_wiki / "index-linker.md").write_text(
        "---\ntype: Concept\ntitle: Index Linker\n---\n# Index Linker\n\nZurueck zum [Index](./index.md).\n",
        encoding="utf-8",
    )
    resp_idx_link = client.get("/LLMWikiNG/wiki/main/index-linker")
    assert resp_idx_link.status_code == 200
    assert "Orphaned Links" not in resp_idx_link.text
