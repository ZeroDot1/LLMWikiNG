# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Wissensgraph-Daten für vis.js.

Portiert aus llmWiki.py. Jetzt mit In-Memory-Cache:
- build_graph_data() cached das komplette Graph-Dict pro Wiki.
- Invalidierung via mtime-Fingerabdruck des Wiki-Verzeichnisses.
- Separate paginated API für große Wikis (>500 Knoten).
"""

import re
from collections import deque

from core.config import WIKI_DIR, BASE_PATH, wiki_path, list_wikis
from services.tags import extract_tags
from services.wiki import get_all_wiki_pages
from services.cache import get_cache

_MAX_CLIQUE_TRIANGLES = 2_000
_MAX_CLIQUE_TETRAHEDRA = 2_000


def _build_title_matcher(pages: list[dict]) -> list[dict]:
    """Build an Aho-Corasick matcher for page titles, once per graph build."""
    nodes: list[dict] = [{"next": {}, "fail": 0, "outputs": [], "output_link": 0}]
    for page in pages:
        title = str(page.get("title") or "").strip().lower()
        if len(title) < 5:
            continue
        state = 0
        for char in title:
            child = nodes[state]["next"].get(char)
            if child is None:
                child = len(nodes)
                nodes[state]["next"][char] = child
                nodes.append({"next": {}, "fail": 0, "outputs": [], "output_link": 0})
            state = child
        nodes[state]["outputs"].append((page["slug"], title))

    queue: deque[int] = deque(nodes[0]["next"].values())
    while queue:
        parent = queue.popleft()
        for char, child in nodes[parent]["next"].items():
            failure = nodes[parent]["fail"]
            while failure and char not in nodes[failure]["next"]:
                failure = nodes[failure]["fail"]
            failure = nodes[failure]["next"].get(char, 0)
            nodes[child]["fail"] = failure
            nodes[child]["output_link"] = failure if nodes[failure]["outputs"] else nodes[failure]["output_link"]
            queue.append(child)
    return nodes


def _find_title_mentions(text: str, matcher: list[dict]):
    """Yield title slugs found with regex-word-boundary semantics."""
    text = text.lower()
    state = 0
    for index, char in enumerate(text):
        while state and char not in matcher[state]["next"]:
            state = matcher[state]["fail"]
        state = matcher[state]["next"].get(char, 0)
        output_state = state
        while output_state:
            for slug, phrase in matcher[output_state]["outputs"]:
                start = index + 1 - len(phrase)
                before_word = start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_")
                after_word = index + 1 < len(text) and (text[index + 1].isalnum() or text[index + 1] == "_")
                if (phrase[0].isalnum() or phrase[0] == "_") == before_word:
                    continue
                if (phrase[-1].isalnum() or phrase[-1] == "_") == after_word:
                    continue
                yield slug
            output_state = matcher[output_state]["output_link"]


class _CliqueComplexTooLarge(Exception):
    """The exact clique complex exceeds the bounded homology workload."""


def build_graph_data(wiki: str = "main") -> dict:
    """Liefert Knoten und Kanten des Wikis für vis.js.

    Ergebnis wird in-memory gecached. Cache wird bei Datei-Änderungen
    automatisch invalidiert (mtime-basiert).
    """
    cache = get_cache()
    root = wiki_path(wiki)
    cache_key = f"graph:{wiki}"

    return cache.get_or_compute(cache_key, root, lambda: _build_graph_uncached(wiki))


def build_graph_data_paginated(
    wiki: str = "main",
    page: int = 0,
    page_size: int = 200,
    tag_filter: str | None = None,
) -> dict:
    """Gibt einen paginierten Ausschnitt des Graphen zurück.

    Für große Wikis (>500 Knoten) kann das Frontend schrittweise
    nachladen. Gibt immer alle Kanten zurück, aber nur die Knoten
    des aktuellen Segments (damit Kanten-Rendering korrekt bleibt).

    Args:
        wiki: Wiki-Name.
        page: Null-basierter Seitenindex.
        page_size: Anzahl Knoten pro Seite.
        tag_filter: Wenn gesetzt, nur Knoten mit diesem Tag.

    Returns:
        Dict mit ``nodes``, ``edges``, ``total_nodes``, ``page``,
        ``page_size``, ``total_pages``.
    """
    if wiki == "__all__":
        full = build_graph_data_all()
    else:
        full = build_graph_data(wiki)
    all_nodes: list[dict] = full["nodes"]
    all_edges: list[dict] = full["edges"]

    if tag_filter:
        prefix = f"tag-{tag_filter.lower()}"
        all_nodes = [n for n in all_nodes if n.get("group", "").startswith(prefix)]
        visible_ids = {n["id"] for n in all_nodes}
        all_edges = [e for e in all_edges if e["from"] in visible_ids or e["to"] in visible_ids]

    total = len(all_nodes)
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = max(0, min(page, total_pages - 1))
    start = page * page_size
    page_nodes = all_nodes[start : start + page_size]

    # Nur Kanten zurückgeben, bei denen mindestens ein Endpunkt in der
    # aktuellen Seite liegt (sonst sehr viele irrelevante Kanten)
    page_ids = {n["id"] for n in page_nodes}
    page_edges = [e for e in all_edges if e["from"] in page_ids or e["to"] in page_ids]

    return {
        "nodes": page_nodes,
        "edges": page_edges,
        "total_nodes": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def _build_graph_uncached(wiki: str) -> dict:
    """Interne Funktion – baut Graph-Daten ohne Cache."""
    nodes: list[dict] = []
    edges: list[dict] = []
    page_tags: dict[str, list[str]] = {}

    wiki_pages = get_all_wiki_pages(wiki)
    wiki_slugs = {page["slug"]: page["title"] for page in wiki_pages}
    slug_by_bundle_path = {page["bundle_path"]: page["slug"] for page in wiki_pages}
    title_matcher = _build_title_matcher(wiki_pages)
    root = wiki_path(wiki)
    from services.okf import load_okf_frontmatter, path_field_references, resolve_bundle_reference

    for page in wiki_pages:
        slug = page["slug"]
        title = page["title"]

        group = "page"
        page_type = page.get("type", "concept")
        timestamp = ""
        event_time = ""
        tags: list[str] = []

        filepath = root / page.get("bundle_path", f"{slug}.md")
        if filepath.exists():
            try:
                content = filepath.read_text(encoding="utf-8", errors="replace")
                declared_relations: dict[str, str] = {}
                metadata: dict = {}
                try:
                    metadata = dict(load_okf_frontmatter(content).metadata)
                except Exception:
                    pass
                tags = extract_tags(content)
                if tags:
                    page_tags[slug] = tags
                if metadata:
                    relations = metadata.get("relations", []) if isinstance(metadata, dict) else []
                    if isinstance(relations, list):
                        for relation in relations:
                            if not isinstance(relation, dict):
                                continue
                            target = relation.get("target") or relation.get("to") or relation.get("slug")
                            relation_type = relation.get("type") or relation.get("relation")
                            if not isinstance(target, str) or not isinstance(relation_type, str) or relation_type not in {
                                "causal", "entity", "semantic", "temporal"
                            }:
                                continue
                            target_slug = re.sub(r"^\./|\.md$", "", target.strip(), flags=re.IGNORECASE)
                            target_slug = target_slug.lower().replace(" ", "-").replace("_", "-")
                            declared_relations[target_slug] = relation_type
                    if metadata.get("source"):
                        group = "source"
                    timestamp = str(metadata.get("timestamp") or metadata.get("updated") or "")
                    event_time = str(metadata.get("event_time") or metadata.get("occurred_at") or "")

                seen = set()
                from services.wiki import extract_link_paths_from_content
                bundle_path = page.get("bundle_path", f"{slug}.md")
                for target_path in extract_link_paths_from_content(content, bundle_path, bundle_root=root):
                    t_slug = slug_by_bundle_path.get(target_path)
                    if not t_slug:
                        continue
                    if t_slug in wiki_slugs and t_slug != slug and t_slug not in seen:
                        seen.add(t_slug)
                        edges.append({
                            "from": slug,
                            "to": t_slug,
                            "relation": declared_relations.get(t_slug, "entity"),
                        })

                # OKF v0.3 path fields form graph edges only when they resolve
                # to another concept inside this bundle; assets remain non-concepts.
                for reference in path_field_references(metadata):
                    target_path = resolve_bundle_reference(
                        reference, bundle_path, bundle_root=root, allow_legacy_fallback=True,
                    )
                    if not target_path or not target_path.lower().endswith(".md"):
                        continue
                    target_slug = slug_by_bundle_path.get(target_path)
                    if target_slug and target_slug != slug and target_slug not in seen:
                        seen.add(target_slug)
                        edges.append({"from": slug, "to": target_slug, "relation": "entity", "path_field": True})

                # Latente Entity-Verknuepfungen (MAGMA Slow-Path-Aequivalent):
                # Erwaehnt eine Seite den exakten Titel einer anderen Seite im Fließtext?
                # Auf die ersten 25.000 Zeichen begrenzt, damit große Volltext-Wikis schnell bleiben.
                body_lower = re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL)[:25000].lower()
                for target_slug in _find_title_mentions(body_lower, title_matcher):
                    if target_slug == slug or target_slug in seen:
                        continue
                    target_title = wiki_slugs[target_slug]
                    seen.add(target_slug)
                    edges.append({
                        "from": slug,
                        "to": target_slug,
                        "relation": "entity",
                        "latent": True,
                        "title": f"Erwaehnt Konzept: {target_title}",
                    })
            except Exception:
                pass

        if slug in ("index", "log", "ingestlater"):
            group = "system"
        elif tags:
            group = f"tag-{tags[0]}"

        nodes.append({
            "id": slug,
            "label": title,
            "group": group,
            "type": page_type,
            "timestamp": timestamp,
            "event_time": event_time,
            "url": f"{BASE_PATH}/wiki/{wiki}/{slug}",
        })

    # Tag-basierte Kanten hinzufügen (Verknüpfung von Seiten mit gemeinsamen Tags)
    existing_edges = {(e["from"], e["to"]) for e in edges}
    existing_edges.update({(e["to"], e["from"]) for e in edges})

    tag_pages: dict[str, list[str]] = {}
    for slug, tags in page_tags.items():
        for tag in tags:
            tag_pages.setdefault(tag, []).append(slug)
    page_order = {page["slug"]: index for index, page in enumerate(wiki_pages)}
    page_tag_sets = {slug: set(tags) for slug, tags in page_tags.items()}

    for page in wiki_pages:
        slug1 = page["slug"]
        candidates: set[str] = set()
        for tag in page_tags.get(slug1, ()):
            candidates.update(tag_pages[tag])
        for slug2 in sorted(candidates, key=page_order.__getitem__):
            if page_order[slug2] <= page_order[slug1]:
                continue
            shared_tags = page_tag_sets[slug1].intersection(page_tag_sets[slug2])
            if shared_tags and (slug1, slug2) not in existing_edges and (slug2, slug1) not in existing_edges:
                edges.append({
                    "from": slug1,
                    "to": slug2,
                    "relation": "semantic",
                    "color": "#a0c0f0",
                    "dashes": True,
                    "title": f"Gemeinsame Tags: {', '.join(shared_tags)}"
                })
                existing_edges.add((slug1, slug2))

    return {"nodes": nodes, "edges": edges}


def build_graph_data_all() -> dict:
    """Kombinierter Graph über ALLE Wikis.

    Node-IDs werden mit dem Wiki-Slug praefixiert (``wiki::slug``), damit
    es keine Kollisionen zwischen verschiedenen Wikis gibt.
    Die URL zeigt weiterhin auf das korrekte Wiki.
    """
    cache = get_cache()
    cache_key = "graph:__all__"
    # Kein einzelnes root für Cache-Invalidierung – wir geben None
    cached = cache.get(cache_key, None)
    if cached is not None:
        return cached

    all_nodes: list[dict] = []
    all_edges: list[dict] = []
    known_ids: set[str] = set()

    for w in list_wikis():
        wiki_name = w["name"]
        wiki_slug = w["slug"]

        try:
            full = _build_graph_uncached(wiki_slug)
        except Exception:
            continue

        for n in full.get("nodes", []):
            orig_id = n["id"]
            prefixed = f"{wiki_slug}::{orig_id}"
            n["id"] = prefixed
            n["wiki"] = wiki_slug
            n["wiki_name"] = wiki_name
            n["original_id"] = orig_id
            # Update URL to keep it working
            if orig_id in n.get("url", ""):
                n["url"] = f"{BASE_PATH}/wiki/{wiki_slug}/{orig_id}"
            all_nodes.append(n)
            known_ids.add(prefixed)

        for e in full.get("edges", []):
            e["from"] = f"{wiki_slug}::{e['from']}" if e.get("from") else e.get("from")
            e["to"] = f"{wiki_slug}::{e['to']}" if e.get("to") else e.get("to")
            all_edges.append(e)

    result = {"nodes": all_nodes, "edges": all_edges}
    cache.set(cache_key, result, None)
    return result


def build_multi_graph(wiki: str = "main") -> dict:
    """Erstellt eine MAGMA-kompatible Multi-Graph-Sicht (4 orthogonale Relationen).

    Partitioniert Kanten in die vier orthogonalen Teilgraphen:
    - ``temporal``: Chronologische Kanten zwischen explizit datierten Ereignissen
    - ``causal``: Kausale / Widerspruchs-Kanten
    - ``entity``: Explizite Wiki-Verknuepfungen (Entity/Concept-Links)
    - ``semantic``: Tag-basierte semantische Aehnlichkeitskanten
    """
    cache = get_cache()
    slug = "__all__" if wiki == "__all__" else wiki
    root = None if slug == "__all__" else wiki_path(slug)
    cache_key = f"multi-graph:{slug}"

    def _build() -> dict:
        base = build_graph_data_all() if wiki == "__all__" else build_graph_data(wiki)
        return _build_multi_graph_from_base(base)

    return cache.get_or_compute(cache_key, root, _build)


def _build_multi_graph_from_base(base: dict) -> dict:
    """Build orthogonal MAGMA views from the cached base graph."""
    nodes = base.get("nodes", [])
    edges = base.get("edges", [])

    views: dict[str, list[dict]] = {
        "temporal": [],
        "causal": [],
        "entity": [],
        "semantic": [],
    }

    for edge in edges:
        rel = edge.get("relation", "entity")
        views.setdefault(rel, []).append(edge)

    timestamped = sorted(
        (n for n in nodes if n.get("event_time")),
        key=lambda n: str(n["event_time"]),
    )
    for prev_node, next_node in zip(timestamped, timestamped[1:]):
        views["temporal"].append({
            "from": prev_node["id"],
            "to": next_node["id"],
            "relation": "temporal",
            "title": f"{prev_node['event_time']} → {next_node['event_time']}",
        })

    return {
        "nodes": nodes,
        "edges": edges,
        "views": views,
    }


def _gf2_rank(rows: list[int]) -> int:
    """Berechnet den Matrixrang über GF(2) mittels Bitmasken-Gauß-Elimination."""
    pivots: dict[int, int] = {}
    for r in rows:
        while r:
            msb = r.bit_length() - 1
            if msb in pivots:
                r ^= pivots[msb]
            else:
                pivots[msb] = r
                break
    return len(pivots)


def _clique_homology_counts(
    n_vertices: int,
    undir_edges: list[tuple[int, int]],
    adj: dict[int, set[int]],
) -> tuple[int, int, int, int, list[tuple[int, int, int]], list[tuple[int, int, int, int]]]:
    """Berechnet Dreiecke, Tetraeder sowie Betti-1/Betti-2 im Cliquen-Komplex über GF(2)."""
    triangles: list[tuple[int, int, int]] = []
    for a, b in undir_edges:
        for c in adj[a] & adj[b]:
            if c > b:
                triangles.append((a, b, c))
                if len(triangles) > _MAX_CLIQUE_TRIANGLES:
                    raise _CliqueComplexTooLarge

    tetrahedra: list[tuple[int, int, int, int]] = []
    for a, b, c in triangles:
        for d in adj[a] & adj[b] & adj[c]:
            if d > c:
                tetrahedra.append((a, b, c, d))
                if len(tetrahedra) > _MAX_CLIQUE_TETRAHEDRA:
                    raise _CliqueComplexTooLarge
    r1 = _gf2_rank([(1 << a) | (1 << b) for a, b in undir_edges])
    edge_idx = {e: i for i, e in enumerate(undir_edges)}
    r2 = _gf2_rank([
        (1 << edge_idx[(a, b)]) | (1 << edge_idx[(a, c)]) | (1 << edge_idx[(b, c)])
        for a, b, c in triangles
    ])
    tri_idx = {t: i for i, t in enumerate(triangles)}
    r3 = _gf2_rank([
        (1 << tri_idx[(a, b, c)])
        | (1 << tri_idx[(a, b, d)])
        | (1 << tri_idx[(a, c, d)])
        | (1 << tri_idx[(b, c, d)])
        for a, b, c, d in tetrahedra
    ])
    beta1_clique = max(0, (len(undir_edges) - r1) - r2)
    beta2_clique = max(0, (len(triangles) - r2) - r3)
    return len(triangles), len(tetrahedra), beta1_clique, beta2_clique, triangles, tetrahedra


def _find_minimal_hollow_sphere(
    keep_vertices: set[int],
    undir_edges: list[tuple[int, int]],
    adj: dict[int, set[int]],
) -> list[int]:
    """Grenzt eine minimale Knotenmenge für eine erkannte Betti-2-Hohlkugel ein."""
    cur = set(keep_vertices)

    def _beta2(subset: set[int]) -> int:
        ordered = sorted(subset)
        remap = {v: i for i, v in enumerate(ordered)}
        sub_edges = sorted((remap[a], remap[b]) for a, b in undir_edges if a in subset and b in subset)
        sub_adj: dict[int, set[int]] = {i: set() for i in range(len(ordered))}
        for a, b in sub_edges:
            sub_adj[a].add(b)
            sub_adj[b].add(a)
        _, _, _, b2, _, _ = _clique_homology_counts(len(ordered), sub_edges, sub_adj)
        return b2

    for v in sorted(keep_vertices, key=lambda x: len(adj[x]), reverse=True):
        if len(cur) <= 6:
            break
        if _beta2(cur - {v}) >= 1:
            cur.remove(v)
    return sorted(cur)


def analyze_graph_tda(wiki: str = "main", graph: dict | None = None) -> dict:
    """Topologische Datenanalyse (TDA) eines Wissensgraphen (Dichte & Betti-0/1/2).

    Berechnet für den ungerichteten Wissensgraphen und dessen Cliquen-Komplex
    die Zusammenhangskomponenten (Betti-0), Schleifen (Betti-1) sowie 2D-Hohlkugeln
    (Betti-2) über GF(2).
    """
    base = graph if graph is not None else (
        build_graph_data_all() if wiki == "__all__" else build_graph_data(wiki)
    )
    nodes = base.get("nodes", [])
    edges = base.get("edges", [])

    node_ids = sorted({n["id"] for n in nodes if "id" in n} | {
        ep for e in edges for ep in (e.get("from"), e.get("to")) if ep
    })
    v_count = len(node_ids)
    idx = {nid: i for i, nid in enumerate(node_ids)}

    undir_set: set[tuple[int, int]] = set()
    for e in edges:
        src, dst = e.get("from"), e.get("to")
        if src in idx and dst in idx and src != dst:
            a, b = sorted((idx[src], idx[dst]))
            undir_set.add((a, b))
    undir_edges = sorted(undir_set)
    e_count = len(undir_edges)

    adj: dict[int, set[int]] = {i: set() for i in range(v_count)}
    for a, b in undir_edges:
        adj[a].add(b)
        adj[b].add(a)

    seen: set[int] = set()
    components = 0
    for i in range(v_count):
        if i in seen:
            continue
        components += 1
        stack = [i]
        seen.add(i)
        while stack:
            cur = stack.pop()
            for nxt in adj[cur]:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)

    isolated_nodes = [node_ids[i] for i in range(v_count) if not adj[i]]
    low_degree_nodes = [
        {"id": node_ids[i], "degree": len(adj[i])}
        for i in sorted(range(v_count), key=lambda x: (len(adj[x]), node_ids[x]))
        if 0 < len(adj[i]) <= 3
    ][:10]

    density = (2.0 * e_count / (v_count * (v_count - 1))) if v_count > 1 else 0.0
    avg_degree = (2.0 * e_count / v_count) if v_count > 0 else 0.0
    betti_1_graph = max(0, e_count - v_count + components)

    exact_homology = v_count <= 250 and e_count <= 3000
    triangles: int | None = None
    tetrahedra: int | None = None
    betti_1_clique: int | None = None
    betti_2_clique: int | None = None
    hollow_sphere_nodes: list[str] = []

    if exact_homology and v_count > 0:
        try:
            triangles, tetrahedra, betti_1_clique, betti_2_clique, _, _ = _clique_homology_counts(
                v_count, undir_edges, adj
            )
            if betti_2_clique > 0:
                hollow_idxs = _find_minimal_hollow_sphere(set(range(v_count)), undir_edges, adj)
                hollow_sphere_nodes = [node_ids[i] for i in hollow_idxs]
        except _CliqueComplexTooLarge:
            exact_homology = False
    elif exact_homology:
        triangles = tetrahedra = betti_1_clique = betti_2_clique = 0

    return {
        "nodes": v_count,
        "edges_directed": len(edges),
        "edges_undirected": e_count,
        "density": round(density, 4),
        "density_percent": round(density * 100.0, 2),
        "avg_degree": round(avg_degree, 2),
        "betti_0": components,
        "betti_1_graph": betti_1_graph,
        "betti_1_clique": betti_1_clique,
        "betti_2_clique": betti_2_clique,
        "triangles": triangles,
        "tetrahedra": tetrahedra,
        "exact_homology": exact_homology,
        "isolated_nodes": isolated_nodes,
        "low_degree_nodes": low_degree_nodes,
        "hollow_sphere_nodes": hollow_sphere_nodes,
    }
