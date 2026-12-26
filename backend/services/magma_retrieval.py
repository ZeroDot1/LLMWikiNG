# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – MAGMA-inspiriertes Multi-Graph-Retrieval.

Implementiert zentrale Konzepte aus "MAGMA: A Multi-Graph based Agentic
Memory Architecture for AI Agents" (arXiv:2601.03236v2):
- Intent-Aware Query Routing (WHY, WHEN, ENTITY, SEMANTIC)
- Adaptive Policy-Gewichte ueber orthogonale Relationen (causal, temporal, entity, semantic)
- Multi-Hop Topological Traversal mit Hop-Decay
- Reciprocal Rank Fusion (RRF) ueber Matrix-, Local- und Graph-Signale
- Struktur-bewusste Linearisierung (chronologisch fuer WHEN, relational fuer WHY/ENTITY)
"""

import asyncio
import math

from services.async_utils import run_blocking
from datetime import datetime, timedelta, UTC
import re

from core.config import slugify_wiki
from services.graph import build_multi_graph
from services.search import local_search, matrix_search

_INTENT_WEIGHTS: dict[str, dict[str, float]] = {
    "WHY": {"causal": 0.55, "entity": 0.20, "semantic": 0.15, "temporal": 0.10},
    "WHEN": {"temporal": 0.55, "entity": 0.20, "semantic": 0.15, "causal": 0.10},
    "ENTITY": {"entity": 0.50, "semantic": 0.25, "causal": 0.15, "temporal": 0.10},
    "SEMANTIC": {"semantic": 0.45, "entity": 0.30, "causal": 0.15, "temporal": 0.10},
}

_WHY_PATTERN = re.compile(
    r"\b(warum|wieso|weshalb|ursache|grund|begr(?:ü|ue)ndung|folge|konsequenz|widerspruch|why|because|cause|reason|effect|contradict)\b",
    re.IGNORECASE,
)
_WHEN_PATTERN = re.compile(
    r"\b(wann|zeitlich|chronologisch|zuletzt|seit|vorher|nachher|historie|verlauf|when|timeline|history|recent|before|after)\b",
    re.IGNORECASE,
)
_ENTITY_PATTERN = re.compile(
    r"\b(wer|welche[rs]?|verkn(?:ü|ue)pfung|verbindung|entit(?:ä|ae)t|who|which|entity|relation|link|connected)\b",
    re.IGNORECASE,
)
_STOP_TOKENS = {"der", "die", "das", "und", "oder", "ist", "ein", "eine", "the", "and", "for", "with"}
_PACK_TOKEN_RE = re.compile(r"[\w]+|[^\w\s]", re.UNICODE)
_PACK_MAX_PAGE_BYTES = 512 * 1024
_PACK_MAX_RESULTS = 16


def estimate_context_tokens(text: str) -> int:
    """Return a conservative, dependency-free token estimate for context packing.

    This is a budget heuristic, not a tokenizer for any specific model. Counting
    words and punctuation separately avoids the substantial undercount from a
    simple ``len(text) / 4`` rule on code, URLs, and many non-English strings.
    """
    if not text:
        return 0
    return max(1, math.ceil(sum(1 for _ in _PACK_TOKEN_RE.finditer(text)) * 1.35))


def _query_sections(body: str, query: str, *, max_chars: int) -> list[str]:
    """Select relevant Markdown sections without retaining or returning whole pages."""
    terms = {term.casefold() for term in _extract_content_tokens(query) if len(term) > 2}
    if not terms:
        return [body[:max_chars].strip()] if body.strip() else []
    sections: list[str] = []
    current: list[str] = []
    for line in body.splitlines():
        if line.startswith("#") and current:
            sections.append("\n".join(current).strip())
            current = []
        current.append(line)
    if current:
        sections.append("\n".join(current).strip())
    scored = []
    for index, section in enumerate(sections):
        if not section:
            continue
        folded = section.casefold()
        score = sum(folded.count(term) for term in terms)
        if score:
            scored.append((score, -index, section))
    selected: list[str] = []
    remaining = max_chars
    for _, _, section in sorted(scored, reverse=True):
        if remaining <= 0:
            break
        excerpt = section[:remaining].strip()
        if excerpt:
            selected.append(excerpt)
            remaining -= len(excerpt)
    return selected


async def pack_context_for_query(
    wiki: str,
    query: str,
    *,
    max_tokens: int = 8000,
    hops: int = 1,
    limit: int = 16,
    exclude_slugs: set[str] | None = None,
) -> dict:
    """Build a bounded, source-attributed context from query-relevant concepts.

    Retrieval uses the indexed Matrix/FTS search path. It deliberately avoids
    loading the complete MAGMA graph or running a second corpus scan: candidate
    selection remains the index's job, while only a bounded set of page files
    is opened for excerpts and provenance. The token count is an estimate.
    """
    query = (query or "").strip()[:1000]
    if not query:
        raise ValueError("query must not be empty")
    max_tokens = max(128, min(int(max_tokens), 12000))
    hops = max(0, min(int(hops), 3))
    limit = max(1, min(int(limit), _PACK_MAX_RESULTS))
    # ``adaptive_hybrid_retrieve`` also scans local Markdown and builds the
    # complete MAGMA graph for each call. That is useful for graph exploration,
    # but defeats bounded context retrieval on large wikis. Matrix search
    # already owns the local-search fallback when no shards are configured.
    retrieval = await matrix_search(query, wiki, num_results=limit)
    intent, _ = classify_query_intent(query)
    candidates = []
    for result in retrieval.get("results", []):
        candidate = dict(result)
        candidate["rrf_score"] = result.get("score", 0)
        candidates.append(candidate)
    from core.config import wiki_path
    from services.async_utils import run_blocking
    from services.okf import load_okf_frontmatter
    from core.paths import is_safe_bundle_file

    fixed_header = (
        f"# Retrieved wiki context\n\nQuery: {query[:120]}\n"
        f"Wiki scope: {wiki}\nIntent: {intent}\n"
    )
    remaining_tokens = max(0, max_tokens - estimate_context_tokens(fixed_header))
    pages: list[dict] = []
    blocks: list[str] = [fixed_header.rstrip()]
    for item in candidates:
        if str(item.get("slug") or "") in (exclude_slugs or set()):
            continue
        if remaining_tokens < 48:
            break
        page_wiki = str(item.get("wiki") or wiki)
        if wiki in ("all", "__all__"):
            page_wiki = str(item.get("wiki") or "main")
        slug = str(item.get("slug") or "")

        def _load_candidate_page() -> tuple[Path, object] | None:
            resolved_root = wiki_path(page_wiki, create=False).resolve()
            resolved_path = safe_context_page_path(resolved_root, slug, item)
            if not resolved_path or not is_safe_bundle_file(resolved_path, resolved_root):
                return None
            stat = resolved_path.stat()
            if stat.st_size > _PACK_MAX_PAGE_BYTES:
                raw = read_context_prefix(resolved_path, _PACK_MAX_PAGE_BYTES)
            else:
                raw = resolved_path.read_text(encoding="utf-8", errors="replace")
            return resolved_path, load_okf_frontmatter(raw)

        try:
            loaded = await run_blocking(_load_candidate_page)
        except (OSError, ValueError):
            continue
        if not loaded:
            continue
        path, post = loaded
        title = str(post.metadata.get("title") or item.get("title") or slug)[:240]
        description = str(post.metadata.get("description") or "")[:400]
        source_values = post.metadata.get("sources") or []
        if isinstance(source_values, (str, dict)):
            source_values = [source_values]
        source_lines = []
        safe_sources = []
        for source in source_values[:8] if isinstance(source_values, list) else []:
            if isinstance(source, str):
                safe_sources.append(source[:300])
                source_lines.append(f"- {source[:300]}")
            elif isinstance(source, dict):
                resource = str(source.get("resource") or "")[:300]
                label = str(source.get("title") or resource)[:160]
                date_value = str(source.get("last_modified") or "")[:80]
                safe_sources.append({"id": str(source.get("id") or "")[:100], "title": label,
                                     "resource": resource, "last_modified": date_value})
                source_lines.append(f"- {label}: {resource}" + (f" (source date: {date_value})" if date_value else ""))
        section = [f"## {title}", f"Wiki page: /LLMWikiNG/wiki/{page_wiki}/{slug}"]
        if description:
            section.append(f"Summary: {description}")
        if source_lines:
            section.extend(["", "### Sources", *source_lines])
        provenance_block = "\n".join(section)
        provenance_tokens = estimate_context_tokens(provenance_block)
        if provenance_tokens > remaining_tokens:
            # Never return a page excerpt with its source section silently
            # chopped off. Skip the page if its provenance cannot fit.
            continue
        excerpt_budget = max(0, remaining_tokens - provenance_tokens)
        excerpts = _query_sections(post.content, query, max_chars=min(6000, excerpt_budget * 2))
        rendered = provenance_block
        if excerpts:
            candidate = rendered + "\n\n### Relevant excerpt\n" + "\n\n".join(excerpts)
            estimated_candidate = estimate_context_tokens(candidate)
            if estimated_candidate <= remaining_tokens:
                rendered = candidate
            else:
                # Excerpts are expendable navigation aids; provenance is not.
                excerpt_text = "\n\n".join(excerpts)
                while excerpt_text and estimate_context_tokens(
                    provenance_block + "\n\n### Relevant excerpt\n" + excerpt_text
                ) > remaining_tokens:
                    excerpt_text = excerpt_text[: max(0, len(excerpt_text) - max(8, len(excerpt_text) // 12))].rstrip()
                if excerpt_text:
                    rendered = provenance_block + "\n\n### Relevant excerpt\n" + excerpt_text
        estimated = estimate_context_tokens(rendered)
        blocks.extend(["", rendered])
        current_context = "\n".join(blocks)
        current_tokens = estimate_context_tokens(current_context)
        if current_tokens > max_tokens:
            blocks = blocks[:-2]
            break
        remaining_tokens = max_tokens - current_tokens
        from core.config import BASE_PATH
        pages.append({
            "wiki": page_wiki,
            "slug": slug,
            "title": title,
            "url": f"{BASE_PATH}/wiki/{page_wiki}/{slug}",
            "rrf_score": item.get("rrf_score"),
            "sources": safe_sources,
            "estimated_tokens": estimated,
        })

    context = "\n".join(blocks)
    used_tokens = estimate_context_tokens(context)
    # Preserve readable Markdown while guaranteeing the estimate stays in budget.
    while used_tokens > max_tokens and len(blocks) > 1:
        blocks.pop()
        pages.pop()
        context = "\n".join(blocks)
        used_tokens = estimate_context_tokens(context)
    if used_tokens > max_tokens:
        context = f"# Retrieved wiki context\nQuery: {query[:24]}"
        used_tokens = estimate_context_tokens(context)
    if used_tokens > max_tokens:
        context = "# Wiki context"
        used_tokens = estimate_context_tokens(context)
    return {
        "wiki": wiki,
        "query": query,
        "max_tokens": max_tokens,
        "used_tokens": used_tokens,
        "token_count_kind": "conservative_estimate_not_model_tokenizer",
        "intent": intent,
        "pages": pages,
        "neighbors": [],
        "retrieval_source": retrieval.get("source", "matrix"),
        "graph_traversal": {
            "requested_hops": hops,
            "used_hops": 0,
            "reason": "Full-graph traversal is excluded from bounded context packing.",
        },
        "context_markdown": context,
    }


def safe_context_page_path(root, slug: str, item: dict):
    """Resolve an existing candidate path under the selected wiki bundle."""
    from pathlib import Path
    clean_slug = str(slug).replace("\\", "/")
    if not clean_slug or any(part in {"", ".", ".."} for part in clean_slug.split("/")):
        raise ValueError("unsafe candidate slug")
    candidate = (root / f"{clean_slug}.md").resolve()
    if candidate.is_relative_to(root) and candidate.is_file():
        return candidate
    relative = str(item.get("path") or "")
    prefix = f"wikis/{root.name}/"
    if relative.startswith(prefix):
        alternate = (root / relative[len(prefix):]).resolve()
        if alternate.is_relative_to(root):
            return alternate
    if candidate.is_relative_to(root):
        return candidate
    raise ValueError("candidate escapes wiki bundle")


def read_context_prefix(path, max_bytes: int) -> str:
    with path.open("rb") as stream:
        raw = stream.read(max_bytes)
    return raw.decode("utf-8", errors="replace")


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


def _extract_content_tokens(query: str) -> list[str]:
    cleaned = _WHY_PATTERN.sub(" ", query)
    cleaned = _WHEN_PATTERN.sub(" ", cleaned)
    cleaned = _ENTITY_PATTERN.sub(" ", cleaned)
    return [t for t in re.findall(r"\w{3,}", cleaned) if t.lower() not in _STOP_TOKENS]


def extract_temporal_window(
    query: str,
    now: datetime | None = None,
) -> tuple[str, str] | None:
    """Extrahiert ein optionales Zeitfenster ``(start_iso, end_iso)`` aus der Anfrage."""
    q = (query or "").lower()
    ref = now or datetime.now(UTC)

    year_match = re.search(r"\b(20\d{2})\b", q)
    if year_match:
        yr = year_match.group(1)
        return (f"{yr}-01-01T00:00:00Z", f"{yr}-12-31T23:59:59Z")

    if re.search(r"\b(heute|today)\b", q):
        day = ref.date().isoformat()
        return (f"{day}T00:00:00Z", f"{day}T23:59:59Z")
    if re.search(r"\b(gestern|yesterday)\b", q):
        day = (ref.date() - timedelta(days=1)).isoformat()
        return (f"{day}T00:00:00Z", f"{day}T23:59:59Z")
    if re.search(r"\b(letzte woche|last week)\b", q):
        start = (ref - timedelta(days=7)).strftime("%Y-%m-%dT00:00:00Z")
        end = ref.strftime("%Y-%m-%dT23:59:59Z")
        return (start, end)
    if re.search(r"\b(diesen monat|this month)\b", q):
        start = ref.replace(day=1).strftime("%Y-%m-%dT00:00:00Z")
        end = ref.strftime("%Y-%m-%dT23:59:59Z")
        return (start, end)
    return None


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
                for field, value in item.items():
                    if field not in items[item_key] or not items[item_key][field]:
                        items[item_key][field] = value

    fused: list[dict] = []
    for item_key, rrf_score in sorted(scores.items(), key=lambda pair: pair[1], reverse=True):
        entry = dict(items[item_key])
        entry["rrf_score"] = round(rrf_score, 6)
        fused.append(entry)
    return fused


def _load_graph_for_wiki(wiki: str) -> tuple[dict, bool]:
    """Laedt den Multi-Graph und meldet, ob Node-IDs mit ``wiki::`` praefixiert sind."""
    is_cross_wiki = wiki == "all" or "," in wiki
    graph = build_multi_graph("__all__" if is_cross_wiki else slugify_wiki(wiki))
    return graph, is_cross_wiki


def _to_node_id(item: dict, default_wiki: str, is_cross_wiki: bool) -> str:
    slug = item.get("slug", "")
    if not slug:
        return ""
    if is_cross_wiki and "::" not in slug:
        w_slug = slugify_wiki(item.get("wiki") or default_wiki or "main")
        return f"{w_slug}::{slug}"
    return slug


def _split_node_id(node_id: str, default_wiki: str) -> tuple[str, str]:
    if "::" in node_id:
        w, s = node_id.split("::", 1)
        return w, s
    return default_wiki, node_id


def _anchor_fallback_search(query: str, wiki: str, limit: int) -> list[dict]:
    results = local_search(query, wiki, num_results=max(limit, 10)).get("results", [])
    if results:
        return results
    tokens = _extract_content_tokens(query)
    if not tokens:
        return []
    seen_keys: set[tuple[str, str]] = set()
    collected: list[dict] = []
    for tok in tokens[:4]:
        for hit in local_search(tok, wiki, num_results=limit).get("results", []):
            key = (hit.get("wiki", wiki), hit.get("slug", ""))
            if key[1] and key not in seen_keys:
                seen_keys.add(key)
                collected.append(hit)
    return collected


def _traverse_multi_graph(
    graph: dict,
    anchor_ids: set[str],
    weights: dict[str, float],
    hops: int,
    default_wiki: str,
) -> list[dict]:
    """Fuehrt Policy-gesteuerte Multi-Hop-Traversierung ab den Anchor-Knoten aus."""
    node_map = {n["id"]: n for n in graph.get("nodes", [])}
    views = graph.get("views", {})

    neighbor_scores: dict[str, float] = {}
    neighbor_paths: dict[str, list[str]] = {}
    visited = set(anchor_ids)
    frontier = set(anchor_ids)

    for hop in range(1, max(1, hops) + 1):
        decay = 0.5 ** (hop - 1)
        next_frontier: set[str] = set()
        for rel, view_edges in views.items():
            rel_weight = weights.get(rel, 0.1) * decay
            for edge in view_edges:
                src = edge.get("from")
                dst = edge.get("to")
                if not src or not dst:
                    continue
                if src in frontier and dst not in visited:
                    target, origin = dst, src
                elif dst in frontier and src not in visited and rel != "temporal":
                    target, origin = src, dst
                else:
                    continue
                neighbor_scores[target] = neighbor_scores.get(target, 0.0) + rel_weight
                _, orig_clean = _split_node_id(origin, default_wiki)
                _, tgt_clean = _split_node_id(target, default_wiki)
                neighbor_paths.setdefault(target, []).append(f"{orig_clean} --[{rel}]--> {tgt_clean}")
                next_frontier.add(target)
        visited.update(next_frontier)
        frontier = next_frontier
        if not frontier:
            break

    ranked: list[dict] = []
    for node_id, gscore in sorted(neighbor_scores.items(), key=lambda pair: pair[1], reverse=True):
        node = node_map.get(node_id, {})
        w_slug, clean_slug = _split_node_id(node_id, default_wiki)
        paths = neighbor_paths.get(node_id, [])
        ranked.append({
            "fusion_key": f"{w_slug}::{clean_slug}",
            "slug": clean_slug,
            "title": node.get("label", clean_slug),
            "wiki": node.get("wiki", w_slug),
            "path": f"wikis/{w_slug}/{clean_slug}.md",
            "type": node.get("type", "concept"),
            "timestamp": node.get("timestamp", ""),
            "event_time": node.get("event_time", ""),
            "url": node.get("url", ""),
            "snippet": f"MAGMA-Relation: {', '.join(paths[:2])}" if paths else "",
            "graph_score": round(gscore, 4),
            "relation_paths": paths,
        })
    return ranked


def _finalize_fusion(
    anchor_lists: list[list[dict]],
    graph_ranked: list[dict],
    graph: dict,
    intent: str,
    default_wiki: str,
    is_cross_wiki: bool,
    limit: int,
) -> list[dict]:
    node_map = {n["id"]: n for n in graph.get("nodes", [])}
    prepared_lists: list[list[dict]] = []

    for lst in anchor_lists:
        enriched: list[dict] = []
        for r in lst:
            slug = r.get("slug", "")
            if not slug:
                continue
            item = dict(r)
            w_slug = slugify_wiki(item.get("wiki") or default_wiki)
            item["fusion_key"] = f"{w_slug}::{slug}"
            nid = _to_node_id(item, default_wiki, is_cross_wiki)
            node = node_map.get(nid, {})
            if not item.get("timestamp") and node.get("timestamp"):
                item["timestamp"] = node["timestamp"]
            if not item.get("event_time") and node.get("event_time"):
                item["event_time"] = node["event_time"]
            enriched.append(item)
        if enriched:
            prepared_lists.append(enriched)

    if graph_ranked:
        prepared_lists.append(graph_ranked)

    fused = rrf_fuse(prepared_lists, key="fusion_key")[:limit]
    for item in fused:
        item.pop("fusion_key", None)

    if intent == "WHEN":
        fused.sort(key=lambda item: (str(item.get("event_time") or "9999"), -item.get("rrf_score", 0.0)))

    return fused


def _apply_temporal_boost(
    results: list[dict],
    temporal_window: tuple[str, str] | None,
) -> list[dict]:
    """Markiert und priorisiert Treffer innerhalb eines erkannten Zeitfensters."""
    if not temporal_window or not results:
        return results
    start_iso, end_iso = temporal_window
    in_window: list[dict] = []
    out_window: list[dict] = []
    for item in results:
        ts = str(item.get("event_time") or "")
        if ts and start_iso <= ts <= end_iso:
            item["temporal_match"] = True
            in_window.append(item)
        else:
            out_window.append(item)
    return in_window + out_window


def get_page_magma_relations(wiki: str, slug: str) -> dict[str, list[dict]]:
    """Liefert alle MAGMA-Relationen (causal, entity, semantic, temporal) einer Seite."""
    graph = build_multi_graph(slugify_wiki(wiki))
    node_map = {n["id"]: n for n in graph.get("nodes", [])}
    grouped: dict[str, list[dict]] = {
        "causal": [],
        "entity": [],
        "semantic": [],
        "temporal": [],
    }
    seen: set[tuple[str, str]] = set()

    for rel, view_edges in graph.get("views", {}).items():
        for edge in view_edges:
            src = edge.get("from")
            dst = edge.get("to")
            if src == slug and dst and dst != slug:
                target_id, direction = dst, "outgoing"
            elif dst == slug and src and src != slug:
                target_id, direction = src, "incoming"
            else:
                continue
            if (rel, target_id) in seen:
                continue
            seen.add((rel, target_id))
            target_node = node_map.get(target_id, {})
            grouped.setdefault(rel, []).append({
                "slug": target_id,
                "title": target_node.get("label", target_id),
                "url": target_node.get("url", ""),
                "type": target_node.get("type", "concept"),
                "direction": direction,
                "relation": rel,
            })

    return {rel: items for rel, items in grouped.items() if items}


def synthesize_magma_context(query: str, retrieval: dict) -> str:
    """Linearisiert ein MAGMA-Retrieval-Ergebnis in einen kompakten Kontextblock."""
    intent = retrieval.get("intent", "SEMANTIC")
    lines = [f"MAGMA Context (Query: {query!r}, Intent: {intent})"]
    if retrieval.get("temporal_window"):
        start_iso, end_iso = retrieval["temporal_window"]
        lines.append(f"Temporal Window: {start_iso} .. {end_iso}")
    for idx, item in enumerate(retrieval.get("results", []), 1):
        ts = f" [{item['timestamp']}]" if item.get("timestamp") else ""
        paths = f" via {', '.join(item['relation_paths'][:2])}" if item.get("relation_paths") else ""
        lines.append(f"{idx}. {item.get('title', item.get('slug', '?'))}{ts}{paths}")
    return "\n".join(lines)


def adaptive_graph_retrieve(
    query: str,
    wiki: str = "main",
    limit: int = 10,
    hops: int = 2,
    anchor_results: list[dict] | None = None,
) -> dict:
    """Fuehrt intent-gesteuertes Multi-Graph-Retrieval mit RRF-Fusion (synchron) aus."""
    intent, weights = classify_query_intent(query)
    temporal_window = extract_temporal_window(query)
    default_wiki = "main" if wiki in ("all", "") or "," in wiki else slugify_wiki(wiki)

    if anchor_results is None:
        anchor_results = _anchor_fallback_search(query, wiki, limit)

    if not anchor_results:
        return {"intent": intent, "weights": weights, "temporal_window": temporal_window, "results": [], "neighbors": []}

    graph, is_cross_wiki = _load_graph_for_wiki(wiki)
    anchor_ids = {
        nid for r in anchor_results
        if (nid := _to_node_id(r, default_wiki, is_cross_wiki))
    }
    graph_ranked = _traverse_multi_graph(graph, anchor_ids, weights, hops, default_wiki)
    fused = _finalize_fusion([anchor_results], graph_ranked, graph, intent, default_wiki, is_cross_wiki, limit)
    fused = _apply_temporal_boost(fused, temporal_window)

    clean_neighbors = [{k: v for k, v in nb.items() if k != "fusion_key"} for nb in graph_ranked[:5]]
    return {
        "intent": intent,
        "weights": weights,
        "temporal_window": temporal_window,
        "results": fused,
        "neighbors": clean_neighbors,
    }


async def adaptive_hybrid_retrieve(
    query: str,
    wiki: str = "main",
    limit: int = 10,
    hops: int = 2,
) -> dict:
    """Asynchrones MAGMA-Hybrid-Retrieval: fusioniert Matrix-BM25, Local-Search und Multi-Graph."""
    intent, weights = classify_query_intent(query)
    temporal_window = extract_temporal_window(query)
    default_wiki = "main" if wiki in ("all", "") or "," in wiki else slugify_wiki(wiki)

    matrix_res, local_res = await asyncio.gather(
        matrix_search(query, wiki, num_results=max(limit, 10)),
        run_blocking(_anchor_fallback_search, query, wiki, limit),
    )
    matrix_hits = matrix_res.get("results", [])

    if not matrix_hits and not local_res:
        return {"intent": intent, "weights": weights, "temporal_window": temporal_window, "results": [], "neighbors": []}

    graph, is_cross_wiki = await run_blocking(_load_graph_for_wiki, wiki)
    anchor_ids = {
        nid for r in (matrix_hits + local_res)
        if (nid := _to_node_id(r, default_wiki, is_cross_wiki))
    }
    graph_ranked = _traverse_multi_graph(graph, anchor_ids, weights, hops, default_wiki)
    fused = _finalize_fusion(
        [matrix_hits, local_res],
        graph_ranked,
        graph,
        intent,
        default_wiki,
        is_cross_wiki,
        limit,
    )
    fused = _apply_temporal_boost(fused, temporal_window)

    clean_neighbors = [{k: v for k, v in nb.items() if k != "fusion_key"} for nb in graph_ranked[:5]]
    return {
        "intent": intent,
        "weights": weights,
        "temporal_window": temporal_window,
        "results": fused,
        "neighbors": clean_neighbors,
    }
