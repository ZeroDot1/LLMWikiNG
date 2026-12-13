# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Öffentliche JSON-API (geschützt durch API-Keys).

Alle Endpunkte erfordern einen gültigen API-Key (Header `X-API-Key` oder Query
`api_key`). Schlüssel mit `require_password` benötigen zusätzlich `X-API-Password`
bzw. `api_password` (Anforderung 4).
"""

import asyncio

from services.async_utils import run_blocking
from datetime import datetime, UTC
import json
import os
import re
import subprocess
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from core.config import BASE_PATH, wiki_path, list_wikis, RAW_DIR, EXPORT_DIR, PROJECT_ROOT, APP_VERSION, Path, DATA_DIR, WIKIS_ROOT, save_wiki_meta, slugify_wiki, delete_wiki, SCRATCH_DIR, load_app_config, _atomic_write, invalidate_wiki_list, wiki_catalog_transaction
from api.deps import get_api_user, require_api_admin, require_api_write
from core.storage import (
    list_users,
    create_user,
    delete_user,
    list_keys,
    create_key,
    delete_key,
    list_mcp_keys,
    create_mcp_key,
    update_mcp_key,
    delete_mcp_key,
)
from services.wiki import get_all_wiki_pages, get_wiki_stats, read_wiki_file, get_pending_files, slugify_german, run_ingest_async, run_sync_async
from services.search import matrix_search

from services.graph import analyze_graph_tda, build_graph_data, build_graph_data_paginated, build_multi_graph
from services.lint import run_lint
from services.tags import list_all_tags, get_pages_by_tag, get_all_tags_aggregated
from services.editor import ensure_okf_frontmatter
from services.sources import (
    ensure_source_attribution, list_pages_missing_sources,
)
from services.okf import build_bundle_index_frontmatter
from services.sync import append_okf_log, request_sync_background
from services.audit import log_action, log_action_async
from services.quality import find_similar_pages, record_usage, usage_summary

router = APIRouter(prefix=f"{BASE_PATH}/api/v1")


def _wiki_or_404(wiki: str):
    # Do not create directories while validating a read-only API target.
    # ``wiki_path`` defaults to create=True, which previously made requests
    # for unknown wiki slugs silently create empty wikis and return 200.
    root = wiki_path(wiki, create=False)
    if not root.exists():
        raise HTTPException(status_code=404, detail=f"Wiki '{wiki}' nicht gefunden")
    return root


@router.get("/wikis")
async def api_list_wikis(user: dict = Depends(get_api_user)):
    return {"wikis": await run_blocking(list_wikis)}


@router.patch("/wikis/{wiki}/okf-metadata")
async def api_update_okf_bundle_metadata(
    wiki: str, request: Request, user: dict = Depends(require_api_admin),
):
    """Update OKF bundle-root metadata without replacing the index document."""
    await run_blocking(_wiki_or_404, wiki)
    try:
        body = await request.json()
        if not isinstance(body, dict) or not body:
            raise ValueError("A non-empty JSON object is required")
        from services.okf import update_bundle_metadata
        metadata = await run_blocking(update_bundle_metadata, wiki, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await run_blocking(append_okf_log, "api-okf-metadata", "index.md", "OKF bundle metadata updated via API", wiki)
    request_sync_background(wiki, force=True)
    await log_action_async(
        action="api_okf_bundle_metadata_update",
        details=f"OKF bundle metadata updated for wiki '{wiki}'",
        username=user.get("username"), user_id=user.get("id"), request=request,
    )
    return {"ok": True, "wiki": wiki, "metadata": metadata}


@router.post("/wikis")
async def api_create_wiki(request: Request, admin: dict = Depends(require_api_admin)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Ungültiger JSON-Body")
    name = (body.get("name") or "").strip()
    slug = (body.get("slug") or "").strip()
    description = (body.get("description") or "").strip()
    if not name or not slug:
        raise HTTPException(status_code=400, detail="name und slug erforderlich")
    slug = slugify_wiki(slug)
    
    def create_bundle():
        with wiki_catalog_transaction():
            d = WIKIS_ROOT / slug
            if d.exists():
                raise HTTPException(status_code=409, detail="Wiki existiert bereits")
            d.mkdir(parents=True)
            (d / "index.md").write_text(
                f'{build_bundle_index_frontmatter(name, description)}\n# {name}\n\n> Wiki index for **{name}**.\n',
                encoding="utf-8",
            )
            (d / "log.md").write_text(
                f'# Wiki activity log\n\n## {datetime.now(UTC).date().isoformat()}\n'
                f"- **Create**: Wiki '{name}' created via API\n",
                encoding="utf-8",
            )
            save_wiki_meta(slug, name, description)

    await run_blocking(create_bundle)
    return {"ok": True, "slug": slug}


@router.delete("/wikis/{wiki}")
async def api_delete_wiki(wiki: str, admin: dict = Depends(require_api_admin)):
    if wiki == "main":
        raise HTTPException(status_code=400, detail="Standard-Wiki kann nicht gelöscht werden")
    def delete_bundle():
        with wiki_catalog_transaction():
            d = wiki_path(wiki, create=False)
            if not d.is_dir():
                return False
            return delete_wiki(wiki)

    if not await run_blocking(delete_bundle):
        raise HTTPException(status_code=404, detail="Wiki nicht gefunden")
    from services.cache import invalidate_wiki_cache
    await run_blocking(invalidate_wiki_cache, wiki)
    await run_blocking(log_action,
        action="wiki_delete",
        details=f"Wiki '{wiki}' deleted via REST API",
        user_id=admin.get("id"),
        username=admin.get("username"),
    )
    return {"ok": True}


@router.put("/wikis/{wiki}")
async def api_update_wiki(wiki: str, request: Request, admin: dict = Depends(require_api_admin)):
    """Bearbeitet die Metadaten eines bestehenden Wikis (Name, Beschreibung, Slug)."""
    d = WIKIS_ROOT / wiki
    if not await run_blocking(d.exists):
        raise HTTPException(status_code=404, detail="Wiki nicht gefunden")
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Ungültiger JSON-Body")
    name = (body.get("name") or "").strip()
    description = (body.get("description") or "").strip()
    new_slug = (body.get("slug") or "").strip()

    if not name:
        raise HTTPException(status_code=400, detail="Name ist erforderlich")

    if new_slug and new_slug != wiki:
        new_slug = slugify_wiki(new_slug)
        if new_slug == wiki:
            pass
        else:
            new_d = WIKIS_ROOT / new_slug
            if await run_blocking(new_d.exists):
                raise HTTPException(status_code=409, detail="Ein Wiki mit diesem Slug existiert bereits")
            await run_blocking(d.rename, new_d)
            wikis_file = DATA_DIR / "wikis.json"
            if await run_blocking(wikis_file.exists):
                try:
                    wikis_data = json.loads(await run_blocking(wikis_file.read_text, encoding="utf-8"))
                    wikis_data = [w for w in wikis_data if w.get("slug") != wiki]
                    wikis_data.append({
                        "slug": new_slug,
                        "name": name,
                        "description": description,
                        "created_at": datetime.now(UTC).isoformat(),
                    })
                    await run_blocking(_atomic_write, wikis_file, json.dumps(wikis_data, indent=2, ensure_ascii=False))
                except Exception:
                    pass
            meta = new_d / "wiki.json"
            try:
                await run_blocking(_atomic_write,
                    meta,
                    json.dumps({"name": name, "description": description}, indent=2, ensure_ascii=False),
                )
            except Exception:
                pass
            invalidate_wiki_list()
            return {"ok": True, "slug": new_slug}

    await run_blocking(save_wiki_meta, wiki, name, description)
    return {"ok": True, "slug": wiki}


@router.get("/wikis/{wiki}/pages")
async def api_list_pages(wiki: str, user: dict = Depends(get_api_user)):
    await run_blocking(_wiki_or_404, wiki)
    return {"wiki": wiki, "pages": await run_blocking(get_all_wiki_pages, wiki)}


@router.get("/sources/missing")
async def api_pages_missing_sources(
    wiki: str = "all", limit: int = 100, offset: int = 0,
    include_complete: bool = False,
    user: dict = Depends(get_api_user),
):
    if wiki not in ("all", "__all__"):
        _wiki_or_404(wiki)
    return await run_blocking(
        list_pages_missing_sources, wiki, limit=limit, offset=offset,
        include_complete=include_complete,
    )


@router.get("/sources/reviews")
async def api_list_source_reviews(
    wiki: str = "all", status: str = "needs_human_review", limit: int = 100, offset: int = 0,
    user: dict = Depends(get_api_user),
):
    if wiki not in ("all", "__all__"):
        _wiki_or_404(wiki)
    from services.source_reviews import list_source_reviews
    try:
        return await run_blocking(
            list_source_reviews, wiki, status=status, limit=limit, offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/sources/spot-checks/current")
async def api_current_source_spot_check(
    week: str | None = None, user: dict = Depends(get_api_user),
):
    from services.source_spot_checks import get_weekly_claim_sample
    try:
        return await run_blocking(get_weekly_claim_sample, week)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sources/spot-checks/{item_id}/result")
async def api_record_source_spot_check(
    item_id: str, request: Request, user: dict = Depends(require_api_write),
):
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("JSON object required")
        from services.source_spot_checks import record_weekly_claim_result
        result = await run_blocking(
            record_weekly_claim_result, item_id,
            outcome=body.get("outcome"),
            claim_locator=body.get("claim_locator", ""),
            notes=body.get("notes", ""),
            existing_review_id=body.get("existing_review_id", ""),
            claim=body.get("claim", ""),
            reason=body.get("reason", ""),
            source_ids=body.get("source_ids"),
            reviewed_by=f"api:{user.get('username', 'unknown')}",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    matching = next((item for item in result["items"] if item.get("item_id") == item_id), None)
    if matching and matching.get("new_review_id"):
        request_sync_background(matching["wiki"], force=True)
    return {"ok": True, **result}


@router.post("/wikis/{wiki}/pages/{slug:path}/source-reviews")
async def api_flag_source_review(
    wiki: str, slug: str, request: Request, user: dict = Depends(require_api_write),
):
    await run_blocking(_wiki_or_404, wiki)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("JSON object required")
        from services.source_reviews import flag_source_review
        finding, created = await run_blocking(
            flag_source_review, wiki, slug,
            claim=body.get("claim"), reason=body.get("reason"),
            source_ids=body.get("source_ids"), flagged_by=f"api:{user.get('username', 'unknown')}",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    request_sync_background(wiki, force=True)
    return {"ok": True, "created": created, "wiki": wiki, "slug": slug, "review": finding}


@router.patch("/wikis/{wiki}/pages/{slug:path}/source-reviews/{review_id}")
async def api_resolve_source_review(
    wiki: str, slug: str, review_id: str, request: Request,
    user: dict = Depends(require_api_write),
):
    _wiki_or_404(wiki)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("JSON object required")
        resolution = body.get("resolution")
        from services.source_reviews import resolve_source_review
        finding = await run_blocking(
            resolve_source_review, wiki, slug, review_id,
            resolution=resolution, resolved_by=f"api:{user.get('username', 'unknown')}",
            resolution_type=body.get("resolution_type", "corrected"),
            source_ids=body.get("source_ids"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    request_sync_background(wiki, force=True)
    return {"ok": True, "wiki": wiki, "slug": slug, "review": finding}


@router.patch("/wikis/{wiki}/pages/{slug:path}/sources")
async def api_update_page_sources(
    wiki: str, slug: str, request: Request, user: dict = Depends(get_api_user),
):
    await run_blocking(_wiki_or_404, wiki)
    try:
        body = await request.json()
        if not isinstance(body, dict) or "sources" not in body:
            raise ValueError("sources field is required")
        sources = body["sources"]
        updated = await run_blocking(
            _update_page_source_content, wiki, slug, sources,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await run_blocking(append_okf_log, "api-sources", f"{slug}.md", "Source attribution updated via API", wiki)
    request_sync_background(wiki, force=True)
    await log_action_async(
        action="api_page_sources_update",
        details=f"Source attribution updated for '{slug}' in wiki '{wiki}'",
        username=user.get("username"), user_id=user.get("id"), request=request,
    )
    return {"ok": True, "wiki": wiki, "slug": slug, "sources": updated}


def _update_page_source_content(wiki: str, slug: str, sources):
    from core.paths import safe_page_path, UnsafePathError
    from core.file_locks import lock_path
    from core.config import _atomic_write
    try:
        filepath = safe_page_path(wiki, re.sub(r"\.md$", "", slug))
    except UnsafePathError as exc:
        raise ValueError(str(exc)) from exc
    if not filepath.is_file():
        raise ValueError("Page not found")
    with lock_path(filepath):
        content = filepath.read_text(encoding="utf-8", errors="replace")
        updated = ensure_source_attribution(content, sources)
        _atomic_write(filepath, updated)
    return updated


@router.get("/wikis/{wiki}/page/{slug}")
@router.get("/wikis/{wiki}/pages/{slug:path}")
async def api_get_page(wiki: str, slug: str, user: dict = Depends(get_api_user)):
    await run_blocking(_wiki_or_404, wiki)
    slug = re.sub(r"\.md$", "", slug)
    data = await run_blocking(read_wiki_file, f"{slug}.md", wiki)
    if not data:
        raise HTTPException(status_code=404, detail="Seite nicht gefunden")
    await run_blocking(record_usage, wiki, slug, "api")
    from services.okf import assess_concept, load_okf_frontmatter
    parsed = await run_blocking(load_okf_frontmatter, data["content"])
    from core.config import wiki_path, PROJECT_ROOT
    wiki_root = await run_blocking(wiki_path, wiki)
    bundle_path = Path(data["path"]).relative_to(wiki_root.relative_to(PROJECT_ROOT)).as_posix()
    reserved_name = Path(bundle_path).name.casefold()
    is_reserved = reserved_name in {"index.md", "log.md"}
    is_concept = (
        not is_reserved
        and isinstance(parsed.metadata.get("type"), str)
        and bool(parsed.metadata["type"].strip())
    )
    return {
        "wiki": wiki,
        "slug": slug,
        "content": data["content"],
        "frontmatter": dict(parsed.metadata),
        "document_kind": (
            "bundle-index" if reserved_name == "index.md" else
            "bundle-log" if reserved_name == "log.md" else
            "concept" if is_concept else "markdown-document"
        ),
        "okf_assessment": await run_blocking(assess_concept,
            data["content"], bundle_root=wiki_root, wiki=wiki, source_path=bundle_path,
        ) if is_concept else None,
    }


@router.post("/wikis/{wiki}/pages")
async def api_create_page(wiki: str, request: Request, user: dict = Depends(get_api_user)):
    body = await request.json()
    slug = (body.get("slug") or "").strip()
    content = body.get("content", "")
    tags = body.get("tags")
    allow_duplicate = bool(body.get("allow_duplicate", False))
    if not slug:
        raise HTTPException(status_code=400, detail="slug erforderlich")
    slug = re.sub(r"\.md$", "", slug)
    if slug in ("index", "log", "ingestlater"):
        raise HTTPException(status_code=400, detail="System-Seite kann nicht überschrieben werden")
    slug = await run_blocking(_create_page_sync, wiki, slug, content, tags,
                              allow_duplicate, body.get("sources"))
    try:
        await run_blocking(append_okf_log, "api-create", f"{slug}.md", "Über API erstellt", wiki)
        request_sync_background(wiki)
    except Exception:
        pass
    return {"ok": True, "wiki": wiki, "slug": slug}


def _create_page_sync(wiki: str, slug: str, content: str, tags,
                      allow_duplicate: bool, sources) -> str:
    from core.file_locks import lock_path
    from core.config import _atomic_write
    _wiki_or_404(wiki)
    from core.paths import safe_page_path, UnsafePathError
    try:
        filepath = safe_page_path(wiki, slug)
    except UnsafePathError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    slug = filepath.relative_to(wiki_path(wiki)).with_suffix("").as_posix()
    with lock_path(filepath):
        filepath_exists = filepath.exists()
        if not filepath_exists and not allow_duplicate:
            similar = find_similar_pages(wiki, slug, content, exclude_slug=slug)
            if similar:
                raise HTTPException(
                    status_code=409,
                    detail={"message": "Potential duplicate page detected", "matches": similar, "resolution": "Use allow_duplicate=true to create it anyway."},
                )
        previous_content = None
        if filepath_exists:
            try:
                from services.history import save_version
                old_content = filepath.read_text(encoding="utf-8", errors="replace")
                previous_content = old_content
                save_version(wiki, slug, old_content)
            except Exception:
                pass
        content = ensure_okf_frontmatter(content, title=slug, tags=tags)
        if previous_content:
            from services.okf import preserve_existing_metadata
            content = preserve_existing_metadata(content, previous_content)
        content = ensure_source_attribution(content, sources)
        _atomic_write(filepath, content)
    return slug


@router.get("/wikis/{wiki}/graph")
async def api_graph(wiki: str, user: dict = Depends(get_api_user)):
    await run_blocking(_wiki_or_404, wiki)
    return await run_blocking(build_graph_data, wiki)


@router.get("/wikis/{wiki}/graph/multi")
async def api_graph_multi(wiki: str, user: dict = Depends(get_api_user)):
    """Liefert die 4 orthogonalen MAGMA-Graph-Sichten (temporal, causal, entity, semantic)."""
    if wiki != "all":
        await run_blocking(_wiki_or_404, wiki)
    return await run_blocking(build_multi_graph, "__all__" if wiki == "all" else wiki)


@router.post("/wikis/{wiki}/context-pack")
async def api_context_pack(wiki: str, request: Request, user: dict = Depends(get_api_user)):
    """Return query-focused, source-attributed wiki context within a token estimate."""
    if wiki not in ("all", "__all__"):
        _wiki_or_404(wiki)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("JSON object required")
        cfg = await run_blocking(load_app_config)
        from services.magma_retrieval import pack_context_for_query
        return await pack_context_for_query(
            wiki, str(body.get("query") or ""),
            max_tokens=body.get("max_tokens", cfg.get("context_pack_max_tokens", 8000)),
            hops=body.get("hops", 1),
            limit=body.get("limit", cfg.get("context_pack_limit", 16)),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/wikis/{wiki}/graph/tda")
async def api_graph_tda(wiki: str, user: dict = Depends(get_api_user)):
    """Liefert Topologische Datenanalyse (Dichte, Betti-0/1/2, Hohlkugeln) für das Wiki."""
    if wiki not in ("all", "__all__"):
        await run_blocking(_wiki_or_404, wiki)
    return await run_blocking(analyze_graph_tda, "__all__" if wiki in ("all", "__all__") else wiki)


@router.get("/wikis/{wiki}/graph/magma")
async def api_graph_magma(
    wiki: str,
    q: str = "",
    hops: int = 2,
    limit: int = 10,
    user: dict = Depends(get_api_user),
):
    """Liefert den MAGMA-Query-gesteuerten Subgraph inkl. Intent, Pfaden und Linearisierung."""
    is_all = wiki in ("all", "__all__")
    if not is_all:
        _wiki_or_404(wiki)
    if not q.strip():
        return {"intent": "SEMANTIC", "weights": {}, "subgraph_node_ids": [], "results": [], "neighbors": [], "synthesized_context": ""}
    from services.magma_retrieval import adaptive_hybrid_retrieve, synthesize_magma_context

    scope = "all" if is_all else wiki
    retrieval = await adaptive_hybrid_retrieve(q.strip(), scope, limit=max(1, min(limit, 50)), hops=max(1, min(hops, 3)))
    node_ids: list[str] = []
    for item in retrieval.get("results", []):
        slug = item.get("slug")
        if not slug:
            continue
        nid = f"{item.get('wiki', wiki)}::{slug}" if is_all else slug
        if nid not in node_ids:
            node_ids.append(nid)
    return {
        **retrieval,
        "subgraph_node_ids": node_ids,
        "synthesized_context": synthesize_magma_context(q.strip(), retrieval),
    }


@router.get("/wikis/{wiki}/graph/paginated")
async def api_graph_paginated(
    wiki: str,
    page: int = 0,
    page_size: int = 200,
    tag: str = "",
    user: dict = Depends(get_api_user),
):
    """Paginierter Graph-Endpunkt für große Wikis (>500 Knoten).

    Query-Parameter:
        page: Null-basierter Seitenindex (default 0).
        page_size: Knoten pro Seite (default 200, max 1000).
        tag: Optionaler Tag-Filter.
    """
    await run_blocking(_wiki_or_404, wiki)
    page_size = min(max(1, page_size), 1000)
    return await run_blocking(
        build_graph_data_paginated,
        wiki,
        page=page,
        page_size=page_size,
        tag_filter=tag or None,
    )


@router.get("/cache/stats")
async def api_cache_stats(admin: dict = Depends(require_api_admin)):
    """Gibt aktuelle Cache-Statistiken zurück (nur Admin)."""
    from services.cache import get_cache
    return await run_blocking(get_cache().stats)


@router.post("/cache/clear")
async def api_cache_clear(admin: dict = Depends(require_api_admin)):
    """Leert den gesamten In-Memory-Cache (nur Admin)."""
    from services.cache import get_cache
    await run_blocking(get_cache().clear)
    return {"ok": True, "message": "Cache geleert"}


def _wiki_stats_payload(wiki: str) -> dict:
    _wiki_or_404(wiki)
    from services.analytics import get_magma_graph_stats, get_mcp_usage_stats, get_wiki_analytics
    from services.quality import usage_summary
    return {
        "wiki": wiki,
        **get_wiki_stats(wiki),
        "analytics": get_wiki_analytics(wiki),
        "tags": get_all_tags_aggregated(wiki),
        "usage": usage_summary(wiki),
        "magma": get_magma_graph_stats(wiki),
        "mcp": get_mcp_usage_stats(wiki),
    }


@router.get("/stats")
async def api_stats_default(wiki: str = "main", user: dict = Depends(get_api_user)):
    """Returns the complete statistics payload documented for the API."""
    return await run_blocking(_wiki_stats_payload, wiki)


@router.get("/wikis/{wiki}/stats")
async def api_stats(wiki: str, user: dict = Depends(get_api_user)):
    return await run_blocking(_wiki_stats_payload, wiki)


@router.get("/mcp/stats")
async def api_mcp_stats(wiki: str = "", user: dict = Depends(get_api_user)):
    """Liefert detaillierte MCP-Nutzungsstatistiken (Tool-Calls, Keys, Channels)."""
    from services.analytics import get_mcp_usage_stats
    return await run_blocking(get_mcp_usage_stats, wiki)


@router.get("/wikis/{wiki}/lint")
async def api_lint(wiki: str, user: dict = Depends(get_api_user)):
    _wiki_or_404(wiki)
    return await run_blocking(run_lint, wiki)


@router.get("/maintenance/audit")
async def api_maintenance_audit(wiki: str = "", user: dict = Depends(get_api_user)):
    """Return the latest scheduled all-wiki structural/source-freshness audit."""
    if wiki:
        _wiki_or_404(wiki)
    from services.maintenance_audit import get_latest_maintenance_audit
    return await run_blocking(get_latest_maintenance_audit, wiki or None)


@router.get("/wikis/{wiki}/tags")
async def api_tags(wiki: str, tag: str = "", user: dict = Depends(get_api_user)):
    _wiki_or_404(wiki)
    import asyncio
    if tag:
        pages = await run_blocking(get_pages_by_tag, tag, wiki)
        return {"wiki": wiki, "tag": tag, "pages": pages, "count": len(pages)}
    tags = await run_blocking(list_all_tags, wiki)
    stats = await run_blocking(get_all_tags_aggregated, wiki)
    return {"wiki": wiki, "tags": tags, "stats": stats}


@router.get("/search")
async def api_search(
    request: Request,
    q: str = "",
    wiki: str = "main",
    magma: bool = False,
    user: dict = Depends(get_api_user),
):
    if wiki != "all":
        _wiki_or_404(wiki)
    if not q:
        return {"query": q, "results": [], "local": []}
    result = await matrix_search(q, wiki)
    # matrix_search already uses the local implementation when no Matrix
    # shards exist. Scanning every Markdown file again on every request
    # doubled disk work and saturated the default thread pool under load.
    local = result.get("results", []) if result.get("source") != "matrix" else []
    payload: dict = {"query": q, "wiki": wiki, "results": result.get("results", []), "local": local}
    if result.get("error"):
        payload["error"] = result["error"]
    if magma:
        from services.magma_retrieval import adaptive_hybrid_retrieve
        payload["magma"] = await adaptive_hybrid_retrieve(q, wiki)
    try:
        from services.audit import log_action

        await run_blocking(
            log_action,
            action="search",
            details=f"API-Suche '{q}' in '{wiki}' – {len(result.get('results', []))} Treffer",
            username=user.get("username"),
            user_id=user.get("id"),
            request=request,
        )
    except Exception:
        pass
    return payload


@router.get("/wikis/{wiki}/search")
async def api_wiki_search(
    request: Request,
    wiki: str,
    q: str = "",
    magma: bool = False,
    user: dict = Depends(get_api_user),
):
    """Wiki-spezifische Suche (Alias für GET /search?wiki=…)."""
    _wiki_or_404(wiki)
    if not q:
        return {"query": q, "wiki": wiki, "results": [], "local": []}
    result = await matrix_search(q, wiki)
    local = result.get("results", []) if result.get("source") != "matrix" else []
    payload: dict = {"query": q, "wiki": wiki, "results": result.get("results", []), "local": local}
    if result.get("error"):
        payload["error"] = result["error"]
    if magma:
        from services.magma_retrieval import adaptive_hybrid_retrieve
        payload["magma"] = await adaptive_hybrid_retrieve(q, wiki)
    try:
        from services.audit import log_action

        await run_blocking(
            log_action,
            action="search",
            details=f"API-Suche '{q}' in '{wiki}' – {len(result.get('results', []))} Treffer",
            username=user.get("username"),
            user_id=user.get("id"),
            request=request,
        )
    except Exception:
        pass
    return payload


@router.post("/wikis/{wiki}/sync")
async def api_wiki_sync(request: Request, wiki: str, user: dict = Depends(get_api_user)):
    """Wiki-Sync (Matrix-Index-Update) – Alias für POST /wiki/{wiki}/api/sync."""
    _wiki_or_404(wiki)
    try:
        await run_sync_async(wiki, force=True)
        try:
            from services.audit import log_action

            await log_action_async(
                action="matrix_sync",
                details=f"Sync für Wiki '{wiki}' abgeschlossen",
                username=user.get("username"),
                user_id=user.get("id"),
                request=request,
            )
        except Exception:
            pass
        return {"ok": True, "wiki": wiki, "message": f"Sync für Wiki '{wiki}' abgeschlossen."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Sync fehlgeschlagen: {e}")



@router.get("/status")
async def api_status(user: dict = Depends(get_api_user)):
    wikis = await run_blocking(list_wikis)
    return {
        "authenticated_user": user.get("username"),
        "wikis": [w["name"] for w in wikis],
    }


@router.get("/users")
async def api_list_users(admin: dict = Depends(require_api_admin)):
    users = await run_blocking(list_users)
    return {"users": [{"id": u.get("id"), "username": u.get("username"), "role": u.get("role"), "active": u.get("active", True)} for u in users]}


@router.post("/users")
async def api_create_user(request: Request, admin: dict = Depends(require_api_admin)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Ungültiger JSON-Body")
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    role = body.get("role") or "editor"
    if not username or not password:
        raise HTTPException(status_code=400, detail="username und password erforderlich")
    try:
        await run_blocking(create_user, username, password, role=role)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return JSONResponse(status_code=201, content={"ok": True, "username": username})


@router.delete("/users/{user_id}")
async def api_delete_user(user_id: str, admin: dict = Depends(require_api_admin)):
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="Du kannst dich nicht selbst löschen")
    await run_blocking(delete_user, user_id)
    return {"ok": True}


@router.get("/api-keys")
async def api_list_keys(admin: dict = Depends(require_api_admin)):
    keys = await run_blocking(list_keys)
    return {"api_keys": [{"id": k["id"], "name": k["name"], "scopes": k.get("scopes"), "require_password": k.get("require_password", False), "active": k.get("active", True)} for k in keys]}


@router.post("/api-keys")
async def api_create_key(request: Request, admin: dict = Depends(require_api_admin)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Ungültiger JSON-Body")
    name = (body.get("name") or "").strip()
    require_password = bool(body.get("require_password", False))
    scopes = body.get("scopes") or ["read", "write"]
    if not name:
        raise HTTPException(status_code=400, detail="name erforderlich")
    key_obj, raw = await run_blocking(
        create_key, user_id=admin["id"], name=name,
        require_password=require_password, scopes=scopes,
    )
    return JSONResponse(status_code=201, content={"ok": True, "id": key_obj["id"], "name": name, "api_key": raw})


@router.delete("/api-keys/{key_id}")
async def api_delete_key(key_id: str, admin: dict = Depends(require_api_admin)):
    await run_blocking(delete_key, key_id)
    return {"ok": True}


@router.get("/mcp-keys")
async def api_list_mcp_keys(admin: dict = Depends(require_api_admin)):
    return {"mcp_keys": [
        {
            "id": k["id"],
            "name": k["name"],
            "user_id": k["user_id"],
            "allowed_tools": k.get("allowed_tools", []),
            "active": k.get("active", True),
            "created_at": k.get("created_at"),
            "last_used": k.get("last_used"),
        }
        for k in await run_blocking(list_mcp_keys)
    ]}


@router.get("/mcp-keys/tool-groups")
async def api_list_mcp_tool_groups():
    """Listet alle verfügbaren MCP-Tool-Gruppen auf."""
    from core.config import MCP_TOOL_GROUPS
    return {"tool_groups": MCP_TOOL_GROUPS}


@router.post("/mcp-keys")
async def api_create_mcp_key(request: Request, admin: dict = Depends(require_api_admin)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Ungültiger JSON-Body")
    name = (body.get("name") or "").strip()
    target_user_id = body.get("user_id") or admin["id"]
    allowed_tools = body.get("allowed_tools")
    
    if allowed_tools is None:
        tool_groups = body.get("tool_groups") or []
        if tool_groups:
            from core.config import MCP_TOOL_GROUPS
            allowed_tools = []
            for g in tool_groups:
                if g in MCP_TOOL_GROUPS:
                    allowed_tools.extend(MCP_TOOL_GROUPS[g]["tools"])
            allowed_tools = sorted(set(allowed_tools))
        else:
            allowed_tools = []

    if not name:
        raise HTTPException(status_code=400, detail="name erforderlich")
    key_obj, raw = await run_blocking(create_mcp_key,
        user_id=target_user_id,
        name=name,
        allowed_tools=allowed_tools,
    )
    return JSONResponse(status_code=201, content={
        "ok": True, "id": key_obj["id"], "name": name, "mcp_key": raw,
        "user_id": target_user_id, "allowed_tools": allowed_tools,
    })


@router.delete("/mcp-keys/{key_id}")
async def api_delete_mcp_key(key_id: str, admin: dict = Depends(require_api_admin)):
    await run_blocking(delete_mcp_key, key_id)
    return {"ok": True}


@router.put("/mcp-keys/{key_id}")
async def api_update_mcp_key(key_id: str, request: Request, admin: dict = Depends(require_api_admin)):
    """Aktualisiert einen MCP-Key (Name, User, Allowed Tools/Tool Groups, Status)."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Ungültiger JSON-Body")
    
    changes = {}
    if "name" in body:
        name = str(body["name"]).strip()
        if not name:
            raise HTTPException(status_code=400, detail="Name darf nicht leer sein")
        changes["name"] = name
    if "user_id" in body:
        changes["user_id"] = str(body["user_id"])
    if "active" in body:
        changes["active"] = bool(body["active"])
    
    if "allowed_tools" in body:
        changes["allowed_tools"] = body["allowed_tools"] or []
    elif "tool_groups" in body:
        tool_groups = body["tool_groups"] or []
        from core.config import MCP_TOOL_GROUPS
        allowed = []
        for g in tool_groups:
            if g in MCP_TOOL_GROUPS:
                allowed.extend(MCP_TOOL_GROUPS[g]["tools"])
        changes["allowed_tools"] = sorted(set(allowed))

    updated = await run_blocking(update_mcp_key, key_id, **changes)
    if not updated:
        raise HTTPException(status_code=404, detail="MCP-Key nicht gefunden")
    return {"ok": True, "mcp_key": updated}



@router.post("/wikis/{wiki}/ingest")
async def api_ingest_upload(wiki: str, request: Request, user: dict = Depends(get_api_user)):
    _wiki_or_404(wiki)
    saved = []
    try:
        form = await request.form()
    except Exception:
        raise HTTPException(status_code=400, detail="Multipart-Formulardaten erforderlich")
    files = form.getlist("files") if hasattr(form, "getlist") else []
    if not files:
        f = form.get("file")
        if f:
            files = [f]
    await run_blocking(RAW_DIR.mkdir, parents=True, exist_ok=True)
    for upload in files:
        if hasattr(upload, "filename") and upload.filename:
            original_name = Path(upload.filename).name
            safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", original_name).strip("._") or "source.bin"
            dest = RAW_DIR / f"pending__{slugify_wiki(wiki)}__{uuid4().hex}__{safe_name}"
            await run_blocking(dest.write_bytes, await upload.read())
            saved.append(upload.filename)
    if saved:
        await log_action_async(action="api_ingest_upload", details=f"{len(saved)} Datei(en) via API nach raw/ hochgeladen: {', '.join(saved)} (Wiki: {wiki})", user_id=user.get("id"), username=user.get("username"), request=request)
    return {"ok": True, "wiki": wiki, "saved": saved}


@router.get("/wikis/{wiki}/pending")
async def api_pending(wiki: str, user: dict = Depends(get_api_user)):
    await run_blocking(_wiki_or_404, wiki)
    return {"wiki": wiki, "pending": await run_blocking(get_pending_files, wiki)}


@router.post("/wikis/{wiki}/ingest/process")
async def api_ingest_process(wiki: str, user: dict = Depends(get_api_user)):
    _wiki_or_404(wiki)
    pending = await run_blocking(get_pending_files, wiki)
    processed = []
    errors = []
    backend = os.environ.get("LLM_BACKEND", "ollama")
    from core.config import load_app_config
    cfg = await run_blocking(load_app_config)
    env = os.environ.copy()
    env["LLM_BACKEND"] = backend
    env["OLLAMA_HOST"] = cfg.get("ollama_host", "http://localhost:11434")
    env["OLLAMA_MODEL"] = cfg.get("ollama_model", "llama3.2:3b")

    for item in pending:
        filepath = RAW_DIR / item["name"]
        if not await run_blocking(filepath.exists):
            continue
        try:
            from services.sources import archive_ingest_source
            env["WIKI_DIR"] = str(wiki_path(wiki))
            env["COLLECTION_NAME"] = f"wiki_{wiki}"
            source_name = item.get("source_name", filepath.name)
            env["INGEST_SOURCE_TITLE"] = source_name
            env["INGEST_SOURCE_RESOURCE"] = await run_blocking(
                archive_ingest_source, filepath, wiki, display_name=source_name,
            )
            result = await run_ingest_async(filepath, timeout=120, env=env)
            if result.returncode == 0:
                processed.append(item["name"])
                # The per-wiki archive created above is the durable original;
                # remove the queue copy so later process runs do not ingest it again.
                await run_blocking(filepath.unlink, missing_ok=True)
            else:
                errors.append(f"{item['name']}: {result.stderr.strip() or 'Fehler beim Ingest'}")
        except Exception as e:
            errors.append(f"{item['name']}: {str(e)}")
    try:
        await run_sync_async(wiki)
    except Exception:
        pass
    return {"ok": True, "wiki": wiki, "processed": processed, "errors": errors}


@router.post("/wikis/{wiki}/pages/{slug}/export")
async def api_export_page(wiki: str, slug: str, user: dict = Depends(get_api_user)):
    return await run_blocking(_export_page_sync, wiki, slug)


def _export_page_sync(wiki: str, slug: str):
    _wiki_or_404(wiki)
    slug = re.sub(r"\.md$", "", slug)
    from core.paths import safe_page_path, UnsafePathError
    from core.file_locks import lock_path
    try:
        src = safe_page_path(wiki, slug, create_parents=False)
    except UnsafePathError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    dest = EXPORT_DIR / f"{wiki}__{slug}.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with lock_path(src):
        if not src.is_file():
            raise HTTPException(status_code=404, detail="Seite nicht gefunden")
        content = src.read_text(encoding="utf-8")
    with lock_path(dest):
        _atomic_write(dest, content)
    return {"ok": True, "wiki": wiki, "slug": slug, "exported_to": str(dest.relative_to(PROJECT_ROOT))}


@router.get("/system/status")
async def api_system_status(user: dict = Depends(get_api_user)):
    wikis = await run_blocking(list_wikis)
    stats, users, keys = await asyncio.gather(
        run_blocking(lambda: {w["slug"]: get_wiki_stats(w["slug"]) for w in wikis}),
        run_blocking(list_users),
        run_blocking(list_keys),
    )
    return {
        "version": APP_VERSION,
        "authenticated_user": user.get("username"),
        "users": len(users),
        "api_keys": len(keys),
        "wikis": [{"name": w["name"], "slug": w["slug"], "stats": stats[w["slug"]]} for w in wikis],
    }


@router.get("/wikis/{wiki}/usage")
async def api_wiki_usage(wiki: str, user: dict = Depends(get_api_user)):
    await run_blocking(_wiki_or_404, wiki)
    return {"wiki": wiki, **(await run_blocking(usage_summary, wiki))}


@router.post("/system/sync")
async def api_system_sync(request: Request, user: dict = Depends(get_api_user)):
    results = {}
    for w in await run_blocking(list_wikis):
        try:
            await run_sync_async(w["slug"], force=True)
            results[w["slug"]] = "ok"
        except Exception as e:
            results[w["slug"]] = f"fehler: {e}"
    try:
        from services.audit import log_action

        await log_action_async(
            action="matrix_sync",
            details=f"Sync aller Wikis: {results}",
            username=user.get("username"),
            user_id=user.get("id"),
            request=request,
        )
    except Exception:
        pass
    return {"ok": True, "results": results}


@router.get("/system/audit")
async def api_system_audit(
    limit: int = 50,
    offset: int = 0,
    action: str | None = None,
    category: str | None = None,
    username: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    search: str | None = None,
    admin: dict = Depends(require_api_admin),
):
    from services.audit import get_logs, get_category_stats, get_total_count
    (logs, total), total_all, category_stats = await asyncio.gather(
        run_blocking(get_logs, limit=limit, offset=offset, action=action,
                     category=category, username=username, start_date=start_date,
                     end_date=end_date, search=search),
        run_blocking(get_total_count),
        run_blocking(get_category_stats),
    )
    return {
        "logs": logs,
        "total": total,
        "total_all": total_all,
        "category_stats": category_stats,
        "limit": limit,
        "offset": offset,
    }



@router.get("/system/health")
async def api_system_health(user: dict = Depends(get_api_user)):
    return await run_blocking(_system_health_payload, user)


def _system_health_payload(user: dict):
    """Gesundheitscheck des gesamten Systems.
    
    Prüft kritische Komponenten und gibt Status für jedes Wiki zurück.
    Nutzt persistente SyncStatus-Daten (Plan §6).
    """
    import shutil
    from services.cache import get_cache
    from services.sync import SyncStatus
    from services.status import get_wikis_health_snapshots
    
    wikis_data = []
    all_ok = True
    wikis = list_wikis()
    snapshots = get_wikis_health_snapshots([str(w["slug"]) for w in wikis])
    for w in wikis:
        w_slug = w["slug"]
        root = wiki_path(w_slug)
        sync_status = SyncStatus.load(w_slug)
        health = snapshots[w_slug]
        wiki_info = {
            "name": w["name"],
            "slug": w_slug,
            "exists": root.exists(),
            "page_count": health["page_count"],
            "sync_needed": health["sync_needed"],
            "status": "unknown",
            "sync": sync_status.to_dict() if root.exists() else None,
        }
        if root.exists():
            wiki_info["status"] = "ok" if not wiki_info["sync_needed"] else "sync_pending"
            wiki_info["readiness"] = {
                "okf_issues": health["okf_issues"],
                "changed_sources": health["changed_sources"],
                "broken_references": health["broken_references"],
                "ready": health["ready"],
            }
            if not wiki_info["readiness"]["ready"]:
                all_ok = False
        wikis_data.append(wiki_info)
        if wiki_info["status"] != "ok":
            all_ok = False

    return {
        "status": "healthy" if all_ok else "degraded",
        "version": APP_VERSION,
        "wikis": wikis_data,
        "tools": {
            "matrix": bool(load_app_config().get("enable_matrix", False)),
            "git": shutil.which("git") is not None,
        },
        "cache_entries": get_cache().stats().get("entries", 0),
        "usage": usage_summary(),
        "timestamp": datetime.now(UTC).isoformat(),
    }


@router.get("/system/backups")
async def api_list_backups(admin: dict = Depends(require_api_admin)):
    """Listet alle auf dem Server gespeicherten Backup-Dateien auf."""
    from services.backup import list_server_backups
    backups = await run_blocking(list_server_backups)
    return {"backups": backups, "count": len(backups)}


@router.post("/system/backups")
async def api_create_backup(admin: dict = Depends(require_api_admin)):
    """Erstellt ein neues Backup auf dem Server."""
    from services.backup import create_backup_xz
    from services.audit import log_action
    b_path = await run_blocking(create_backup_xz)
    await log_action_async(action="api_backup_create", details=f"Backup via API erstellt: {b_path.name}", user_id=admin.get("id"), username=admin.get("username"))
    return {"ok": True, "filename": b_path.name, "path": str(b_path)}


@router.post("/system/backups/{filename}/restore")
async def api_restore_backup(filename: str, request: Request, admin: dict = Depends(require_api_admin)):
    """Stellt ein auf dem Server vorhandenes Backup wieder her."""
    from services.backup import get_backup_filepath, restore_backup_xz
    from services.audit import log_action
    from core.storage import list_users, save_users
    
    b_path = await run_blocking(get_backup_filepath, filename)
    if not b_path:
        raise HTTPException(status_code=404, detail="Backup-Datei nicht gefunden")

    current_uid = admin.get("id")
    current_username = admin.get("username")
    current_hash = admin.get("password_hash")
    current_role = admin.get("role", "admin")

    try:
        await run_blocking(restore_backup_xz, b_path)
        if current_username and current_hash and current_uid:
            users = await run_blocking(list_users)
            user_exists = False
            for u in users:
                if u.get("username") == current_username:
                    user_exists = True
                    u["id"] = current_uid
                    break
            if not user_exists:
                users.append({"id": current_uid, "username": current_username, "password_hash": current_hash, "role": current_role, "active": True})
            await run_blocking(save_users, users)

        await log_action_async(action="api_backup_restore", details=f"Backup via API wiederhergestellt: {b_path.name}", user_id=current_uid, username=current_username, request=request)
        try:
            from services.sync import request_sync_background
            request_sync_background("main")
        except Exception:
            pass
        return {"ok": True, "restored": b_path.name}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Restore fehlgeschlagen: {e}")


@router.delete("/system/backups/{filename}")
async def api_delete_backup(filename: str, request: Request, admin: dict = Depends(require_api_admin)):
    """Löscht eine Server-Backup-Datei."""
    from services.backup import delete_server_backup
    from services.audit import log_action
    ok = await run_blocking(delete_server_backup, filename)
    if not ok:
        raise HTTPException(status_code=404, detail="Backup-Datei nicht gefunden oder konnte nicht gelöscht werden")
    await log_action_async(action="api_backup_delete", details=f"Backup via API gelöscht: {filename}", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return {"ok": True, "deleted": filename}



@router.get("/system/update/check")
async def api_update_check(admin: dict = Depends(require_api_admin)):
    """Prueft, ob ein Update auf GitHub verfuegbar ist.

    Nutzt ``git ls-remote`` (read-only) und vergleicht den lokalen Commit-Hash
    mit ``origin/main``. Nur bei Hash-Differenz wird ``git fetch`` ausgefuehrt,
    um die VERSION-Datei auszulesen.
    """
    version_file = PROJECT_ROOT / "VERSION"
    local_version = (await run_blocking(version_file.read_text, encoding="utf-8")).strip() if await run_blocking(version_file.exists) else "unbekannt"

    # Stellt sicher, dass ein Git-Repository existiert
    git_dir_check = await run_blocking(
        subprocess.run,
        ["git", "rev-parse", "--git-dir"],
        capture_output=True, text=True, timeout=5, cwd=str(PROJECT_ROOT),
    )
    if git_dir_check.returncode != 0:
        await run_blocking(
            subprocess.run,
            ["git", "init"],
            capture_output=True, text=True, timeout=5, cwd=str(PROJECT_ROOT),
        )
        await run_blocking(
            subprocess.run,
            ["git", "remote", "add", "origin", "https://github.com/ZeroDot1/LLMWikiNG.git"],
            capture_output=True, text=True, timeout=5, cwd=str(PROJECT_ROOT),
        )

    remote_version = None
    try:
        # 1. Read-only Hash-Vergleich
        ls_proc = await run_blocking(
            subprocess.run,
            ["git", "ls-remote", "origin", "main"],
            capture_output=True, text=True, timeout=15,
            cwd=str(PROJECT_ROOT),
        )
        if ls_proc.returncode == 0 and ls_proc.stdout.strip():
            remote_hash = ls_proc.stdout.strip().split()[0]
            local_hash_proc = await run_blocking(
                subprocess.run,
                ["git", "rev-parse", "HEAD"],
                capture_output=True, text=True, timeout=5,
                cwd=str(PROJECT_ROOT),
            )
            local_hash = local_hash_proc.stdout.strip() if local_hash_proc.returncode == 0 else ""

            if remote_hash == local_hash:
                return {
                    "ok": True,
                    "local_version": local_version,
                    "remote_version": local_version,
                    "update_available": False,
                    "up_to_date": True,
                }

            # 2. Hash-Differenz -> fetch noetig um VERSION zu lesen
            await run_blocking(
                subprocess.run,
                ["git", "fetch", "origin"],
                capture_output=True, text=True, timeout=30,
                cwd=str(PROJECT_ROOT),
            )
            proc = await run_blocking(
                subprocess.run,
                ["git", "show", "origin/main:VERSION"],
                capture_output=True, text=True, timeout=15,
                cwd=str(PROJECT_ROOT),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                remote_version = proc.stdout.strip()

        if not remote_version and ls_proc.returncode == 0:
            import urllib.request
            try:
                raw_url = "https://raw.githubusercontent.com/ZeroDot1/LLMWikiNG/main/VERSION"
                req = urllib.request.Request(raw_url, headers={"User-Agent": "LLMWikiNG-UpdateCheck/2.15"})
                def _fetch_remote_version():
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        return resp.read().decode("utf-8").strip() if resp.status == 200 else None
                remote_version = await run_blocking(_fetch_remote_version)
            except Exception:
                remote_version = None

    except HTTPException:
        raise
    except Exception:
        remote_version = None

    if not remote_version:
        raise HTTPException(status_code=502, detail="Konnte Version von GitHub nicht abrufen.")




    return {
        "ok": True,
        "local_version": local_version,
        "remote_version": remote_version,
        "update_available": local_version != remote_version,
        "up_to_date": local_version == remote_version,
    }


@router.post("/system/update/run")
async def api_update_run(admin: dict = Depends(require_api_admin)):
    """Führt das Update via ``update.sh`` aus.

    Das Skript sichert Benutzerdaten, führt ``git reset --hard origin/main``
    aus und installiert Python-Abhängigkeiten. Der Output wird bereinigt
    (ANSI-Farbcodes entfernt) zurückgegeben.
    """
    update_script = PROJECT_ROOT / "update.sh"
    if not await run_blocking(update_script.exists):
        raise HTTPException(status_code=404, detail="update.sh nicht gefunden.")

    version_file = PROJECT_ROOT / "VERSION"
    old_version = (await run_blocking(version_file.read_text, encoding="utf-8")).strip() if await run_blocking(version_file.exists) else "unbekannt"

    try:
        proc = await run_blocking(
            subprocess.run,
            [str(update_script)],
            capture_output=True, text=True, timeout=300,
            cwd=str(PROJECT_ROOT),
        )
        raw_output = proc.stdout + proc.stderr
        clean_output = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", raw_output)

        new_version = (await run_blocking(version_file.read_text, encoding="utf-8")).strip() if await run_blocking(version_file.exists) else "unbekannt"

        if proc.returncode != 0:
            raise HTTPException(
                status_code=502,
                detail={
                    "message": "Update-Skript fehlgeschlagen.",
                    "old_version": old_version,
                    "new_version": new_version,
                    "exit_code": proc.returncode,
                    "updated": False,
                    "output": clean_output,
                },
            )

        await log_action_async(
            action="system_update",
            details=f"Update von {old_version} nach {new_version} ausgeführt",
            username=admin.get("username"),
            user_id=admin.get("id"),
        )

        return {
            "ok": True,
            "old_version": old_version,
            "new_version": new_version,
            "updated": old_version != new_version,
            "output": clean_output,
        }
    except HTTPException:
        raise
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="Update-Skript hat 300 Sekunden überschritten.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Update fehlgeschlagen: {e}")


import signal as _signal
import threading as _threading


@router.post("/system/restart")
async def api_system_restart(admin: dict = Depends(require_api_admin)):
    """Startet den Webserver neu, damit neuer Code aktiv wird.

    Beendet den aktuellen uvicorn-Worker nach kurzer Verzögerung per
    ``SIGTERM`` (im Hintergrund-Thread, damit die Response gesendet wird).
    Im Docker-Container (``restart: unless-stopped``) oder via Systemd/start.sh
    fährt der Prozess mit dem NEUEN Code neu hoch. Nützlich nach einem Update,
    wenn der laufende Prozess noch alten Code im Speicher hat.

    ACHTUNG: Der Aufruf beendet den Server kurzzeitig – die Antwort wird aber
    noch vor dem Beenden zugestellt.
    """
    def _kill():
        import time
        time.sleep(1)
        try:
            os.kill(os.getpid(), _signal.SIGTERM)
        except Exception:
            pass

    _threading.Thread(target=_kill, daemon=True).start()
    return {"ok": True, "message": "Server-Neustart eingeleitet. Bitte in 5 Sekunden neu laden."}


wiki_api_router = APIRouter(prefix=f"{BASE_PATH}/wiki/{{wiki_name}}/api")


@wiki_api_router.post("/ingest")
async def api_direct_ingest(
    wiki_name: str,
    request: Request,
    user: dict = Depends(get_api_user),
):
    """Direkter Ingest von Dateien, URLs oder reinem Text für ein spezifisches Wiki."""
    slug = slugify_wiki(wiki_name)
    root = wiki_path(slug)
    if not await run_blocking(root.exists):
        raise HTTPException(status_code=404, detail=f"Wiki '{wiki_name}' nicht gefunden")
        
    try:
        form = await request.form()
    except Exception:
        raise HTTPException(status_code=400, detail="Formulardaten erforderlich (multipart/form-data oder urlencoded)")
        
    title = (form.get("title") or "").strip()
    url = (form.get("url") or "").strip()
    text = (form.get("text") or "").strip()
    
    files = form.getlist("files") if hasattr(form, "getlist") else []
    if not files:
        f = form.get("file")
        if f:
            files = [f]

    temp_dir = SCRATCH_DIR
    await run_blocking(temp_dir.mkdir, parents=True, exist_ok=True)
    
    backend = os.environ.get("LLM_BACKEND", "ollama")
    from core.config import load_app_config
    cfg = await run_blocking(load_app_config)
    env = os.environ.copy()
    env["LLM_BACKEND"] = backend
    env["OLLAMA_HOST"] = cfg.get("ollama_host", "http://localhost:11434")
    env["OLLAMA_MODEL"] = cfg.get("ollama_model", "llama3.2:3b")
    env["WIKI_DIR"] = str(root)
    env["RAW_DIR"] = str(RAW_DIR)
    env["COLLECTION_NAME"] = f"wiki_{slug}"

    processed = []
    errors = []
    new_slugs = []

    # Fall 1: URL-Ingest (Herunterladen und in Markdown umwandeln)
    if url:
        temp_filepath = temp_dir / f"web-ingest-{uuid4().hex}.md"
        archive_temp = temp_dir / f"web-source-{uuid4().hex}.html"
        try:
            from services.sources import archive_ingest_source, build_ingest_sources_json, fetch_webpage
            webpage = await run_blocking(fetch_webpage, url)
            page_title = title or webpage["title"]
            await run_blocking(
                temp_filepath.write_text,
                f"# {page_title}\n\n{webpage['content']}\n",
                encoding="utf-8",
            )
            await run_blocking(archive_temp.write_bytes, webpage["raw_bytes"])
            archive_resource = await run_blocking(
                archive_ingest_source, archive_temp, slug, display_name=page_title,
            )
            env["INGEST_SOURCE_TITLE"] = page_title
            env["LLM_BACKEND"] = "none"
            env["INGEST_SOURCE_RESOURCE"] = archive_resource
            env["INGEST_SOURCES_JSON"] = build_ingest_sources_json(
                url, webpage["url"], page_title, archive_resource,
            )
            result = await run_ingest_async(temp_filepath, title=page_title, timeout=120, env=env)
            if result.returncode == 0:
                processed.append(url)
                ns = slugify_german(page_title)
                new_slugs.append(ns)
            else:
                errors.append(f"{url}: {result.stderr.strip()}")
        except Exception as e:
            errors.append(f"{url}: {str(e)}")
        finally:
            for staged in (temp_filepath, archive_temp):
                if await run_blocking(staged.exists):
                    await run_blocking(staged.unlink)

    # Fall 2: Reiner Text-Ingest
    elif text:
        try:
            safe_title = title or "Paste"
            temp_filepath = temp_dir / f"paste-text-{uuid4().hex}.md"
            if not text.startswith("#"):
                text = f"# {safe_title}\n\n{text}"
            await run_blocking(temp_filepath.write_text, text, encoding="utf-8")
            
            cmd = ["./wiki.sh", "ingest", str(temp_filepath)]
            if title:
                cmd += ["--title", title]
            from services.sources import archive_ingest_source
            env["INGEST_SOURCE_TITLE"] = title or safe_title
            env["INGEST_SOURCE_RESOURCE"] = await run_blocking(
                archive_ingest_source, temp_filepath, slug,
                display_name=title or safe_title,
            )
            result = await run_ingest_async(temp_filepath, title=title or None, timeout=120, env=env)
            if result.returncode == 0:
                processed.append(safe_title)
                new_slugs.append(slugify_german(safe_title))
            else:
                errors.append(f"{safe_title}: {result.stderr.strip()}")
            if await run_blocking(temp_filepath.exists):
                await run_blocking(temp_filepath.unlink)
        except Exception as e:
            errors.append(f"Text Ingest: {str(e)}")

    # Fall 3: Datei-Uploads
    elif files:
        for upload in files:
            if hasattr(upload, "filename") and upload.filename:
                temp_filepath = temp_dir / f"upload-{uuid4().hex}-{Path(upload.filename).name}"
                await run_blocking(temp_filepath.write_bytes, await upload.read())

                try:
                    from services.sources import archive_ingest_source
                    env["INGEST_SOURCE_TITLE"] = upload.filename
                    env["INGEST_SOURCE_RESOURCE"] = await run_blocking(
                        archive_ingest_source, temp_filepath, slug,
                        display_name=upload.filename,
                    )
                    result = await run_ingest_async(temp_filepath, title=title or None, timeout=120, env=env)
                    if result.returncode == 0:
                        processed.append(upload.filename)
                        new_slugs.append(slugify_german(title or Path(upload.filename).stem))
                    else:
                        errors.append(f"{upload.filename}: {result.stderr.strip() or 'Fehler beim Ingest'}")
                except Exception as e:
                    errors.append(f"{upload.filename}: {str(e)}")
                finally:
                    if await run_blocking(temp_filepath.exists):
                        await run_blocking(temp_filepath.unlink)
                        
    if processed:
        try:
            await run_sync_async(slug)
        except Exception:
            pass
            
    view_urls = [f"{BASE_PATH}/wiki/{slug}/{s}" for s in new_slugs]
    return {"ok": True, "wiki": slug, "processed": processed, "view_urls": view_urls, "errors": errors}


@wiki_api_router.post("/sync")
async def api_direct_sync(request: Request, wiki_name: str, user: dict = Depends(get_api_user)):
    """Direktes Syncen (Matrix-Index-Update) für ein spezifisches Wiki."""
    slug = slugify_wiki(wiki_name)
    _wiki_or_404(slug)
    try:
        await run_sync_async(slug, force=True)
        try:
            from services.audit import log_action

            await log_action_async(
                action="matrix_sync",
                details=f"Sync für Wiki '{slug}' abgeschlossen",
                username=user.get("username"),
                user_id=user.get("id"),
                request=request,
            )
        except Exception:
            pass
        return {"ok": True, "wiki": slug, "message": f"Sync für Wiki '{slug}' abgeschlossen."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Sync fehlgeschlagen: {e}")


@router.delete("/raw/{filename:path}")
async def api_delete_raw(filename: str, admin: dict = Depends(require_api_admin)):
    """Loescht eine Rohquellen-Datei aus dem raw/-Verzeichnis (Admin only)."""
    result = await run_blocking(_delete_raw_sync, filename)
    await log_action_async(action="raw_delete", details=f"Raw source deleted via REST API: {filename}",
                           user_id=admin.get("id"), username=admin.get("username"))
    return result


def _delete_raw_sync(filename: str) -> dict:
    from core.file_locks import lock_path
    filepath = (RAW_DIR / filename).resolve()
    if not filepath.is_relative_to(RAW_DIR.resolve()):
        raise HTTPException(status_code=400, detail="Pfad-Traversale nicht erlaubt")
    with lock_path(filepath):
        if not filepath.is_file():
            raise HTTPException(status_code=404, detail="Rohquelle nicht gefunden")
        try:
            filepath.unlink()
            return {"ok": True, "deleted": filename}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Fehler beim Loeschen: {e}") from e


@router.post("/raw/delete")
async def api_delete_raw_batch(body: dict, admin: dict = Depends(require_api_admin)):
    """Loescht mehrere Rohquellen-Dateien auf einmal (Admin only)."""
    result = await run_blocking(_delete_raw_batch_sync, body)
    if result["deleted"]:
        await log_action_async(action="raw_delete_batch",
                               details=f"Raw sources deleted via REST API: {', '.join(result['deleted'])}",
                               user_id=admin.get("id"), username=admin.get("username"))
    return result


def _delete_raw_batch_sync(body: dict) -> dict:
    filenames = body.get("filenames", [])
    if not filenames:
        raise HTTPException(status_code=400, detail="Keine Dateinamen angegeben")
    deleted = []
    errors = []
    for filename in filenames:
        try:
            _delete_raw_sync(filename)
            deleted.append(filename)
        except HTTPException as exc:
            errors.append(f"{filename}: {exc.detail}")
    return {"ok": True, "deleted": deleted, "errors": errors, "deleted_count": len(deleted), "error_count": len(errors)}


@router.get("/raw")
async def api_list_raw(user: dict = Depends(get_api_user)):
    """Listet alle Rohdateien auf."""
    return await run_blocking(_list_raw_sync)


def _list_raw_sync() -> dict:
    files = []
    if RAW_DIR.exists():
        for p in RAW_DIR.rglob("*"):
            if p.is_file() and not p.name.startswith("."):
                files.append(str(p.relative_to(RAW_DIR)))
    return {"raw_files": sorted(files), "count": len(files)}


@router.get("/export")
async def api_list_export(user: dict = Depends(get_api_user)):
    """Listet alle exportierten Dateien auf."""
    return await run_blocking(_list_export_sync)


def _list_export_sync() -> dict:
    files = []
    if EXPORT_DIR.exists():
        for p in EXPORT_DIR.rglob("*"):
            if p.is_file() and not p.name.startswith("."):
                files.append(str(p.relative_to(EXPORT_DIR)))
    return {"export_files": sorted(files), "count": len(files)}


@router.get("/system/users")
async def api_system_users(admin: dict = Depends(require_api_admin)):
    """Gibt alle registrierten Benutzer zurück (Admin-only)."""
    return {"users": await run_blocking(list_users)}


@router.get("/system/api-keys")
async def api_system_apikeys(admin: dict = Depends(require_api_admin)):
    """Gibt alle API-Keys zurück (Admin-only)."""
    return {"api_keys": await run_blocking(list_keys)}


# ═══════════════════════════════════════════════════════════════════
# Tailscale & Funnel Integration Endpoints (Admin only)
# ═══════════════════════════════════════════════════════════════════

@router.get("/system/tailscale")
async def api_get_tailscale_config(admin: dict = Depends(require_api_admin)):
    """Returns Tailscale configuration (without raw auth key) and current status."""
    from services.tailscale import load_config, get_status, get_proxy_target
    cfg = load_config()
    status = await get_status()
    # Strip raw/encrypted keys from public response
    safe_cfg = {
        "enabled": cfg.get("enabled", False),
        "hostname": cfg.get("hostname", "llmwiking"),
        "has_auth_key": bool(cfg.get("auth_key_encrypted")),
        "auth_key_hint": cfg.get("auth_key_hint"),
        "app_port": cfg.get("app_port", 8080),
        "proxy_target": get_proxy_target(cfg),
        "funnel_port": cfg.get("funnel_port", 443),
        "funnel_enabled": cfg.get("funnel_enabled", False),
        "serve_enabled": cfg.get("serve_enabled", True),
        "serve_path": cfg.get("serve_path", "/"),
        "extra_args": cfg.get("extra_args", ""),
        "last_status": cfg.get("last_status", {}),
        "updated_at": cfg.get("updated_at"),
        "updated_by": cfg.get("updated_by"),
    }
    return {"config": safe_cfg, "status": status}


@router.post("/system/tailscale")
async def api_save_tailscale_config(request: Request, admin: dict = Depends(require_api_admin)):
    """Saves Tailscale configuration parameters without changing daemon state."""
    from services.tailscale import load_config, save_config, encrypt_tailscale_key
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Ungültiges JSON-Format")

    cfg = load_config()
    cfg["hostname"] = (data.get("hostname") or "llmwiking").strip()
    cfg["app_port"] = int(data.get("app_port") or cfg.get("app_port", 8080))
    if "proxy_target" in data:
        cfg["proxy_target"] = (data.get("proxy_target") or "").strip()
    cfg["funnel_port"] = int(data.get("funnel_port") or cfg.get("funnel_port", 443))
    cfg["funnel_enabled"] = bool(data.get("funnel_enabled", cfg.get("funnel_enabled", False)))
    cfg["serve_enabled"] = bool(data.get("serve_enabled", cfg.get("serve_enabled", True)))
    cfg["extra_args"] = (data.get("extra_args") or "").strip()
    cfg["updated_by"] = admin.get("username")

    auth_key = data.get("auth_key")
    if auth_key and auth_key.strip():
        clean_key = auth_key.strip()
        cfg["auth_key_encrypted"] = encrypt_tailscale_key(clean_key)
        hint_start = clean_key[:12] if len(clean_key) >= 12 else clean_key[:4]
        hint_end = clean_key[-4:] if len(clean_key) >= 4 else ""
        cfg["auth_key_hint"] = f"{hint_start}…{hint_end}"

    save_config(cfg)
    await log_action_async("tailscale_save", details=f"Tailscale-Konfiguration gespeichert (Hostname: {cfg['hostname']})", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return {"ok": True, "message": "Tailscale-Konfiguration gespeichert."}


@router.post("/system/tailscale/setup")
async def api_setup_tailscale(request: Request, admin: dict = Depends(require_api_admin)):
    """One-Click setup: saves parameters, connects to Tailnet and applies serve/funnel."""
    from services.tailscale import setup_all
    try:
        data = await request.json()
    except Exception:
        data = {}

    res = await setup_all(
        hostname=data.get("hostname", "llmwiking"),
        auth_key=data.get("auth_key"),
        app_port=data.get("app_port", 8080),
        proxy_target=data.get("proxy_target"),
        funnel_port=data.get("funnel_port", 443),
        funnel_enabled=data.get("funnel_enabled", False),
        serve_enabled=data.get("serve_enabled", True),
        extra_args=data.get("extra_args", ""),
        actor=admin.get("username") or "admin",
    )
    await log_action_async("tailscale_setup", details=f"Tailscale One-Click Setup ausgeführt (ok={res.get('ok')})", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return res


@router.post("/system/tailscale/up")
async def api_tailscale_up(request: Request, admin: dict = Depends(require_api_admin)):
    """Executes tailscale up."""
    from services.tailscale import load_config, up
    cfg = load_config()
    res = await up(cfg)
    await log_action_async("tailscale_up", details=f"tailscale up (ok={res.get('ok')})", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return res


@router.post("/system/tailscale/down")
async def api_tailscale_down(request: Request, admin: dict = Depends(require_api_admin)):
    """Executes tailscale down."""
    from services.tailscale import down
    res = await down()
    await log_action_async("tailscale_down", details=f"tailscale down (ok={res.get('ok')})", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return res


@router.post("/system/tailscale/apply")
async def api_tailscale_apply(request: Request, admin: dict = Depends(require_api_admin)):
    """Applies serve and funnel settings."""
    from services.tailscale import load_config, apply_serve_funnel
    cfg = load_config()
    res = await apply_serve_funnel(cfg)
    await log_action_async("tailscale_apply", details=f"tailscale serve/funnel angewendet (ok={res.get('ok')})", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return res


@router.post("/system/tailscale/cert")
async def api_tailscale_cert(request: Request, admin: dict = Depends(require_api_admin)):
    """Executes tailscale cert to provision Let's Encrypt SSL/TLS certificate."""
    from services.tailscale import fetch_cert
    res = await fetch_cert()
    await log_action_async("tailscale_cert", details=f"tailscale cert ausgeführt (ok={res.get('ok')})", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return res


@router.post("/system/tailscale/reset")
async def api_tailscale_reset(request: Request, admin: dict = Depends(require_api_admin)):
    """Resets tailscale funnel and serve settings."""
    from services.tailscale import reset_funnel_serve
    res = await reset_funnel_serve()
    await log_action_async("tailscale_reset", details="tailscale funnel & serve zurückgesetzt", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return res


@router.post("/system/tailscale/restart")
async def api_tailscale_restart(request: Request, admin: dict = Depends(require_api_admin)):
    """Restarts Tailscale daemon independently from the main web server."""
    from services.tailscale import restart_tailscale
    res = await restart_tailscale()
    await log_action_async("tailscale_restart", details=f"Tailscale Daemon neugestartet (ok={res.get('ok')})", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return res


@router.get("/system/tailscale/status")
async def api_tailscale_status(admin: dict = Depends(require_api_admin)):
    """Fetches live tailscale status."""
    from services.tailscale import get_status
    return await get_status()


@router.post("/system/tailscale/reveal")
async def api_tailscale_reveal(request: Request, admin: dict = Depends(require_api_admin)):
    """Verifies admin password and decrypts stored Tailscale auth key."""
    from services.tailscale import reveal_auth_key
    try:
        data = await request.json()
        password = data.get("password")
    except Exception:
        raise HTTPException(status_code=400, detail="Ungültiges JSON-Format")

    if not password:
        raise HTTPException(status_code=400, detail="Passwort erforderlich")

    raw_key = reveal_auth_key(password, admin.get("password_hash", ""))
    if not raw_key:
        raise HTTPException(status_code=403, detail="Ungültiges Passwort oder kein Key konfiguriert")

    await log_action_async("tailscale_reveal", details="Tailscale Auth-Key entschlüsselt und angezeigt", user_id=admin.get("id"), username=admin.get("username"), request=request)
    return {"raw_key": raw_key}
