# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – MAGMA-inspiriertes Multi-Graph-Retrieval.

Implementiert zentrale Konzepte aus "MAGMA: A Multi-Graph based Agentic
Memory Architecture for AI Agents" (arXiv:2601.03236v2):
- Intent-Aware Query Routing (WHY, WHEN, ENTITY, SEMANTIC)
- Adaptive Policy-Gewichte ueber orthogonale Relationen (causal, temporal, entity, semantic)
- Reciprocal Rank Fusion (RRF) ueber mehrere Ranking-Signale
- Struktur-bewusste Linearisierung (chronologisch fuer WHEN, relational fuer WHY/ENTITY)
"""

from __future__ import annotations

import re

from services.graph import build_multi_graph
from services.search import local_search

_INTENT_WEIGHTS: dict[str, dict[str, float]] = {
    "WHY": {"causal": 0.55, "entity": 0.20, "semantic": 0.15, "temporal": 0.10},
    "WHEN": {"temporal": 0.55, "entity": 0.20, "semantic": 0.15, "causal": 0.10},
    "ENTITY": {"entity": 0.50, "semantic": 0.25, "causal": 0.15, "temporal": 0.10},
    "SEMANTIC": {"semantic": 0.45, "entity": 0.30, "causal": 0.15, "temporal": 0.10},
}

_WHY_PATTERN = re.compile(
    r"\b(warum|wieso|weshalb|ursache|grund|folge|konsequenz|widerspruch|why|because|cause|reason|effect|contradict)\b",
    re.IGNORECASE,
)
_WHEN_PATTERN = re.compile(
    r"\b(wann|zeitlich|chronologisch|zuletzt|seit|vorher|nachher|historie|verlauf|when|timeline|history|recent|before|after)\b",
    re.IGNORECASE,
)
_ENTITY_PATTERN = re.compile(
    r"\b(wer|welche[rs]?|verknuepfung|verbindung|entitaet|who|which|entity|relation|link|connected)\b",
    re.IGNORECASE,
)


def classify_query_intent(query: str) -> tuple[str, dict[str, float]]:
    """Klassifiziert die Suchanfrage in einen MAGMA-Intent (WHY, WHEN, ENTITY, SEMANTIC)."""
    q = (query or "").strip()
    if _WHY_PATTERN.search(q):
        intent = "WHY"
    elif _WHEN_PATTERN.search(q):
        intent = "WHEN"
    elif _ENTITY_PATTERN.search(q):
        intent = "ENTITY"
    else:
        intent = "SEMANTIC"
    return intent, dict(_INTENT_WEIGHTS[intent])


def rrf_fuse(
    ranked_lists: list[list[dict]],
    key: str = "slug",
    k: int = 60,
) -> list[dict]:
    """Kombiniert mehrere gerankte Ergebnislisten mittels Reciprocal Rank Fusion (RRF)."""
    scores: dict[str, float] = {}
    items: dict[str, dict] = {}

    for lst in ranked_lists:
        for rank, item in enumerate(lst, start=1):
            item_key = item.get(key)
            if not item_key:
                continue
            scores[item_key] = scores.get(item_key, 0.0) + 1.0 / (k + rank)
            if item_key not in items:
                items[item_key] = dict(item)
            else:
                # Bestehende Felder erhalten, fehlende ergaenzen
                for field, value in item.items():
                    if field not in items[item_key] or not items[item_key][field]:
                        items[item_key][field] = value

    fused: list[dict] = []
    for item_key, rrf_score in sorted(scores.items(), key=lambda pair: pair[1], reverse=True):
        entry = dict(items[item_key])
        entry["rrf_score"] = round(rrf_score, 6)
        fused.append(entry)
    return fused


def adaptive_graph_retrieve(
    query: str,
    wiki: str = "main",
    limit: int = 10,
    anchor_results: list[dict] | None = None,
) -> dict:
    """Fuehrt intent-gesteuertes Multi-Graph-Retrieval mit RRF-Fusion aus."""
    intent, weights = classify_query_intent(query)

    if anchor_results is None:
        anchor_results = local_search(query, wiki, num_results=max(limit, 10)).get("results", [])
        if not anchor_results:
            cleaned = _WHY_PATTERN.sub(" ", query)
            cleaned = _WHEN_PATTERN.sub(" ", cleaned)
            cleaned = _ENTITY_PATTERN.sub(" ", cleaned)
            tokens = [t for t in re.findall(r"\w{3,}", cleaned) if t.lower() not in {"der", "die", "das", "und", "oder", "ist", "the", "and", "for"}]
            if tokens:
                seen_slugs: set[str] = set()
                for tok in tokens[:4]:
                    for hit in local_search(tok, wiki, num_results=limit).get("results", []):
                        if hit.get("slug") and hit["slug"] not in seen_slugs:
                            seen_slugs.add(hit["slug"])
                            anchor_results.append(hit)

    if not anchor_results:
        return {"intent": intent, "weights": weights, "results": [], "neighbors": []}

    graph = build_multi_graph("__all__" if wiki == "all" else wiki)
    node_map = {n["id"]: n for n in graph.get("nodes", [])}

    anchor_slugs = {r["slug"] for r in anchor_results if r.get("slug")}
    neighbor_scores: dict[str, float] = {}
    neighbor_paths: dict[str, list[str]] = {}

    for rel, view_edges in graph.get("views", {}).items():
        rel_weight = weights.get(rel, 0.1)
        for edge in view_edges:
            src = edge.get("from")
            dst = edge.get("to")
            if not src or not dst:
                continue
            if src in anchor_slugs and dst not in anchor_slugs:
                target, origin = dst, src
            elif dst in anchor_slugs and src not in anchor_slugs and rel != "temporal":
                target, origin = src, dst
            else:
                continue
            neighbor_scores[target] = neighbor_scores.get(target, 0.0) + rel_weight
            neighbor_paths.setdefault(target, []).append(f"{origin} --[{rel}]--> {target}")

    graph_ranked: list[dict] = []
    for slug, gscore in sorted(neighbor_scores.items(), key=lambda pair: pair[1], reverse=True):
        node = node_map.get(slug, {})
        graph_ranked.append({
            "slug": slug,
            "title": node.get("label", slug),
            "wiki": node.get("wiki", wiki),
            "type": node.get("type", "concept"),
            "timestamp": node.get("timestamp", ""),
            "url": node.get("url", ""),
            "graph_score": round(gscore, 4),
            "relation_paths": neighbor_paths.get(slug, []),
        })

    # Anchor-Knoten mit Timestamp aus Graph anreichern
    enriched_anchors: list[dict] = []
    for r in anchor_results:
        item = dict(r)
        node = node_map.get(item.get("slug", ""), {})
        if not item.get("timestamp") and node.get("timestamp"):
            item["timestamp"] = node["timestamp"]
        enriched_anchors.append(item)

    fused = rrf_fuse([enriched_anchors, graph_ranked], key="slug")[:limit]

    # Struktur-bewusste Linearisierung: bei WHEN-Queries chronologisch ordnen
    if intent == "WHEN":
        fused.sort(key=lambda item: (str(item.get("timestamp") or "9999"), -item.get("rrf_score", 0.0)))

    return {
        "intent": intent,
        "weights": weights,
        "results": fused,
        "neighbors": graph_ranked[:5],
    }
