# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Alle HTML-Routen, Form-POSTs und JSON-Endpoints.

Multi-Wiki-fähig, unter BASE_PATH gemountet und durch require_login geschützt.
"""

import asyncio

from services.async_utils import run_blocking
import os
import json
import re
import shutil
import subprocess
from datetime import date, datetime, UTC
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile as FastAPIUploadFile
from starlette.datastructures import UploadFile as StarletteUploadFile
from fastapi.responses import HTMLResponse, JSONResponse

from core.config import (
    PROJECT_ROOT,
    RAW_DIR,
    EXPORT_DIR,
    SCRATCH_DIR,
    APP_VERSION,
    BASE_PATH,
    CONFIG_FILE,
    DATA_DIR,
    load_app_config,
    slugify_wiki,
    wiki_path,
    list_wikis,
    save_wiki_meta,
    delete_wiki,
    wiki_catalog_transaction,
    update_wiki_bundle,
    MCP_TOOL_GROUPS,
)
from web import render, abort, redirect, urlencode
from api.deps import require_login, require_admin, get_current_user, verify_request_csrf
from services.audit import log_action, log_action_async, get_recent_audit_logs, ALL_CATEGORIES
from core.storage import list_users, list_keys, list_mcp_keys
from services.wiki import (
    get_all_wiki_pages,
    get_global_storage_counts,
    get_wiki_stats,
    read_wiki_file,
    is_text_file,
    find_wiki_slug_for_raw,
    get_pending_files,
    save_to_ingestlater,
    get_wiki_trails,
    extract_links_from_content,
    slugify_german,
    run_ingest_async,
    run_sync_async,
)
from services.markdown import render_markdown, render_markdown_preview
from services.search import matrix_search

from services.sync import is_sync_needed, append_okf_log, request_sync_background
from services.graph import build_graph_data, build_graph_data_paginated, build_graph_data_all
from services.lint import run_lint
from services.status import get_all_wikis_readiness
from services.editor import ensure_okf_frontmatter
from services.sources import (
    editor_source_lines, ensure_source_attribution, list_pages_missing_sources,
    read_source_metadata,
)
from services.okf import build_bundle_index_frontmatter
from services.email_sender import load_smtp_config, save_smtp_config, send_real_email

router = APIRouter(prefix=BASE_PATH, dependencies=[Depends(require_login)])


@router.get("/sources/missing")
async def sources_missing_page(request: Request):
    wiki = request.query_params.get("wiki", "all")
    limit = min(max(int(request.query_params.get("limit", "100")), 1), 500)
    offset = max(int(request.query_params.get("offset", "0")), 0)
    include_complete = request.query_params.get("all_pages", "false").lower() in ("1", "true", "yes")
    result, wikis = await asyncio.gather(
        run_blocking(list_pages_missing_sources, wiki, limit=limit, offset=offset,
                     include_complete=include_complete),
        run_blocking(list_wikis, include_stats=False),
    )
    return await run_blocking(
        render,
        request, "sources_missing.html", active_page="sources_missing",
        wiki=wiki, wikis=wikis, report=result,
        include_complete=include_complete,
        success_msg=request.query_params.get("success_msg"),
    )


@router.post("/sources/missing")
async def sources_missing_update(request: Request):
    form = await request.form()
    wiki = str(form.get("wiki") or "")
    slug = str(form.get("slug") or "")
    all_pages = str(form.get("all_pages") or "0") == "1"
    try:
        offset = max(int(str(form.get("offset") or "0")), 0)
    except ValueError:
        offset = 0
    from core.paths import safe_page_path, UnsafePathError
    try:
        raw_sources = str(form.get("sources") or "")
        await run_blocking(_update_missing_sources_sync, wiki, slug, raw_sources)
        request_sync_background(wiki, force=True)
        current_user = await run_blocking(get_current_user, request) or {}
        await log_action_async(
            action="page_sources_update", details=f"Source attribution updated for '{slug}' in '{wiki}'",
            username=current_user.get("username"), user_id=current_user.get("id"), request=request,
        )
        msg = "Sources updated successfully."
    except (UnsafePathError, ValueError) as exc:
        msg = str(exc)
    return redirect(
        f"{BASE_PATH}/sources/missing?wiki={urlencode(wiki)}&offset={offset}"
        f"&all_pages={'1' if all_pages else '0'}&success_msg={urlencode(msg)}"
    )


def _update_missing_sources_sync(wiki: str, slug: str, raw_sources: str) -> None:
    from core.paths import safe_page_path
    from core.file_locks import lock_path
    from core.config import _atomic_write

    if not raw_sources.strip():
        raise ValueError("Enter at least one source")
    filepath = safe_page_path(wiki, slug)
    with lock_path(filepath):
        if not filepath.is_file():
            raise ValueError("Page not found")
        original = filepath.read_text(encoding="utf-8", errors="replace")
        updated = ensure_source_attribution(original, raw_sources)
        if updated == original:
            raise ValueError("Enter at least one source")
        _atomic_write(filepath, updated)


@router.get("/sources/review")
async def sources_review_page(request: Request):
    from services.source_reviews import list_source_reviews

    wiki = request.query_params.get("wiki", "all")
    status = request.query_params.get("status", "needs_human_review")
    if status not in {"needs_human_review", "resolved", "all"}:
        status = "needs_human_review"
    try:
        limit = min(max(int(request.query_params.get("limit", "100")), 1), 500)
    except ValueError:
        limit = 100
    try:
        offset = max(int(request.query_params.get("offset", "0")), 0)
    except ValueError:
        offset = 0
    report, wikis = await asyncio.gather(
        run_blocking(list_source_reviews, wiki, status=status, limit=limit, offset=offset),
        run_blocking(list_wikis, include_stats=False),
    )
    return await run_blocking(
        render,
        request, "sources_review.html", active_page="sources_review", wiki=wiki,
        wikis=wikis, report=report, status=status,
        success_msg=request.query_params.get("success_msg"),
    )


@router.get("/sources/spot-check")
async def sources_spot_check_page(request: Request):
    from services.source_spot_checks import current_week, get_weekly_claim_sample
    week = request.query_params.get("week") or current_week()
    if not re.fullmatch(r"\d{4}-W\d{2}", week):
        week = current_week()
    try:
        sample = await run_blocking(get_weekly_claim_sample, week)
    except ValueError:
        week = current_week()
        sample = await run_blocking(get_weekly_claim_sample, week)
    return await run_blocking(
        render,
        request, "source_spot_check.html", active_page="sources_spot_check",
        sample=sample, week=week, is_current_week=week == current_week(),
        success_msg=request.query_params.get("success_msg"),
    )


@router.post("/sources/spot-check")
async def sources_spot_check_action(request: Request):
    form = await request.form()
    current_user = await run_blocking(require_login, request)
    verify_request_csrf(request, current_user, str(form.get("csrf_token") or ""))
    reviewer = str(current_user.get("username") or current_user.get("id") or "user")
    item_id = str(form.get("item_id") or "")
    outcome = str(form.get("outcome") or "")
    saved_week = ""
    try:
        from services.source_spot_checks import record_weekly_claim_result
        result = await run_blocking(
            record_weekly_claim_result, item_id,
            outcome=outcome, claim_locator=str(form.get("claim_locator") or ""),
            notes=str(form.get("notes") or ""),
            existing_review_id=str(form.get("existing_review_id") or ""),
            claim=str(form.get("claim") or ""), reason=str(form.get("reason") or ""),
            source_ids=[line.strip() for line in str(form.get("source_ids") or "").splitlines() if line.strip()],
            reviewed_by=f"human:{reviewer}",
        )
        saved_week = result.get("week", "")
        item = next((entry for entry in result["items"] if entry.get("item_id") == item_id), None)
        if item and item.get("new_review_id"):
            request_sync_background(item["wiki"], force=True)
        await log_action_async(
            action="claim_source_spot_check",
            details=f"Weekly claim spot-check {outcome} for sample item {item_id}",
            username=current_user.get("username"), user_id=current_user.get("id"), request=request,
        )
        message = "Spot-check result saved."
    except ValueError as exc:
        message = str(exc)
    week_query = f"&week={urlencode(saved_week)}" if saved_week else ""
    return redirect(f"{BASE_PATH}/sources/spot-check?success_msg={urlencode(message)}{week_query}")


@router.post("/sources/review")
async def sources_review_action(request: Request):
    form = await request.form()
    wiki = str(form.get("wiki") or "main").strip()
    slug = str(form.get("slug") or "").strip()
    try:
        offset = max(int(str(form.get("offset") or "0")), 0)
    except ValueError:
        offset = 0
    current_user = await run_blocking(get_current_user, request) or {}
    actor = f"human:{current_user.get('username') or current_user.get('id') or 'user'}"
    action = str(form.get("action") or "flag")
    try:
        if action == "resolve":
            from services.source_reviews import resolve_source_review

            await run_blocking(
                resolve_source_review, wiki, slug, str(form.get("review_id") or ""),
                resolution=str(form.get("resolution") or ""), resolved_by=actor,
                resolution_type=str(form.get("resolution_type") or "corrected"),
                source_ids=[line.strip() for line in str(form.get("source_ids") or "").splitlines() if line.strip()],
            )
            action_name = "resolved"
        else:
            from services.source_reviews import flag_source_review

            source_ids = [line.strip() for line in str(form.get("source_ids") or "").splitlines() if line.strip()]
            await run_blocking(
                flag_source_review, wiki, slug,
                claim=str(form.get("claim") or ""), reason=str(form.get("reason") or ""),
                source_ids=source_ids, flagged_by=actor,
            )
            action_name = "flagged"
        request_sync_background(wiki, force=True)
        await log_action_async(
            action="source_claim_review", details=f"Source review {action_name} for '{slug}' in '{wiki}'",
            username=current_user.get("username"), user_id=current_user.get("id"), request=request,
        )
        message = "Review saved."
    except ValueError as exc:
        message = str(exc)
    return redirect(
        f"{BASE_PATH}/sources/review?wiki={urlencode(wiki)}&offset={offset}&success_msg={urlencode(message)}"
    )


def _read_version() -> str:
    version_file = PROJECT_ROOT / "VERSION"
    if version_file.exists():
        return version_file.read_text(encoding="utf-8").strip()
    return APP_VERSION


def _highlight_text(text: str, query: str) -> str:
    import html

    if not query:
        return html.escape(text)
    escaped_text = html.escape(text)
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    return pattern.sub(lambda m: f'<mark class="search-highlight">{m.group(0)}</mark>', escaped_text)


def _parse_week_string(s: str):
    m = re.match(r"^(\d{4})-[Ww](\d{1,2})$", s.strip())
    if not m:
        raise ValueError()
    return int(m.group(1)), int(m.group(2))


def _default_wiki() -> str:
    wikis = list_wikis(include_stats=False)
    slugs = [w.get("slug") for w in wikis if w.get("slug")]
    if "main" in slugs:
        return "main"
    return slugs[0] if slugs else "main"


def _existing_bundle_link_slugs(content: str, source_path: str, bundle_root: Path) -> set[str]:
    """Return app slugs for existing in-bundle files, including non-concepts/assets."""
    from core.paths import is_safe_bundle_file
    from services.wiki import extract_link_paths_from_content

    existing: set[str] = set()
    for target in extract_link_paths_from_content(
        content, source_path, bundle_root=bundle_root,
    ):
        candidate = bundle_root / target
        if not candidate.exists() and not Path(target).suffix:
            candidate = candidate.with_suffix(".md")
        if not candidate.is_file() or not is_safe_bundle_file(candidate, bundle_root):
            continue
        relative = candidate.relative_to(bundle_root).as_posix()
        if relative.lower().endswith(".md"):
            relative = relative[:-3]
        existing.add(relative.lower().replace(" ", "-").replace("_", "-"))
    return existing


def _wiki_root_or_404(wiki: str) -> Path:
    """Resolve an existing wiki without creating directories for bad input."""
    root = wiki_path(wiki, create=False)
    if not root.exists() or not root.is_dir():
        raise HTTPException(status_code=404, detail=f"Wiki '{wiki}' not found")
    return root


@router.get("/")
async def dashboard(request: Request):
    query = request.query_params.get("q", "").strip()
    if query:
        return redirect(f"{BASE_PATH}/search?q={urlencode(query)}")

    wikis = await run_blocking(list_wikis, include_stats=False)
    default = await run_blocking(_default_wiki)
    from services.status import get_dashboard_snapshot_for_ui

    async def _safe_readiness() -> dict:
        try:
            return await run_blocking(get_all_wikis_readiness, wikis)
        except Exception:
            return {"ready": False, "issues": 0, "changed_sources": 0, "usage": {}, "wiki_count": len(wikis), "attention_wikis": []}

    dashboard_data, readiness = await asyncio.gather(
        run_blocking(get_dashboard_snapshot_for_ui, wikis, default),
        _safe_readiness(),
    )

    return await run_blocking(
        render,
        request, "dashboard.html",
        active_page="home",
        wikis=wikis,
        wiki_stats=dashboard_data["wiki_stats"],
        wiki_count=dashboard_data["wiki_count"],
        stats=dashboard_data["stats"],
        recent_pages=dashboard_data["recent_pages"],
        readiness=readiness,
        mcp_stats=dashboard_data["mcp_stats"],
        magma_stats=dashboard_data["magma_stats"],
        wiki_analytics=dashboard_data["wiki_analytics"],
        recent_logs=dashboard_data["recent_logs"],
        dashboard_refreshing=dashboard_data["dashboard_refreshing"],
        dashboard_last_checked=dashboard_data["dashboard_last_checked"],
        dashboard_refresh_error=dashboard_data["dashboard_refresh_error"],
        sync_status=request.query_params.get("sync_status", ""),
        sync_msg=request.query_params.get("sync_msg", ""),
    )


@router.get("/dashboard/refresh-status")
async def dashboard_refresh_status(request: Request):
    """Poll the existing dashboard worker without rescanning the wiki corpus."""
    from services.status import get_dashboard_refresh_state_for_ui
    return await run_blocking(get_dashboard_refresh_state_for_ui)


def _recent_pages_payload(before_mtime: float | None = None, before_wiki: str = "", before_slug: str = "") -> dict:
    """Return one bounded page of the global modification-time listing.

    Unlike ``/wiki/all/``, this path does not construct the multi-graph or
    reread every page body to extract tags. It scans the cached page catalogs
    and retains at most one page plus a look-ahead row in memory.
    """
    import heapq
    import math

    page_size = 50
    wikis = list_wikis(include_stats=False)
    cursor = (before_mtime, before_wiki, before_slug) if before_mtime is not None else None
    newest: list[tuple[float, str, str, dict]] = []
    total = 0
    for wiki in wikis:
        wiki_slug = str(wiki.get("slug") or "")
        if not wiki_slug:
            continue
        for page in get_all_wiki_pages(wiki_slug):
            mtime = page.get("mtime")
            slug = str(page.get("slug") or "")
            if not isinstance(mtime, (int, float)) or not math.isfinite(mtime) or not slug:
                continue
            total += 1
            key = (float(mtime), wiki_slug, slug)
            if cursor is not None and key >= cursor:
                continue
            row = {
                "wiki": wiki_slug,
                "wiki_name": str(wiki.get("name") or wiki_slug),
                "slug": slug,
                "title": str(page.get("title") or slug),
                "description": str(page.get("desc") or ""),
                "type": str(page.get("type") or "concept"),
                "updated": datetime.fromtimestamp(float(mtime), tz=UTC).strftime("%Y-%m-%d %H:%M UTC"),
            }
            entry = (key[0], key[1], key[2], row)
            if len(newest) < page_size + 1:
                heapq.heappush(newest, entry)
            elif key > newest[0][:3]:
                heapq.heapreplace(newest, entry)

    ordered = sorted(newest, key=lambda entry: entry[:3], reverse=True)
    has_more = len(ordered) > page_size
    rows = [entry[3] for entry in ordered[:page_size]]
    next_cursor = None
    if has_more and rows:
        last = ordered[page_size - 1]
        next_cursor = {"before_mtime": last[0], "before_wiki": last[1], "before_slug": last[2]}
    return {"pages": rows, "total": total, "has_more": has_more, "next_cursor": next_cursor}


@router.get("/recent-pages")
async def recent_pages_page(request: Request):
    """Paginated global list for the dashboard's recently changed pages."""
    import math

    raw_mtime = request.query_params.get("before_mtime", "")
    try:
        before_mtime = float(raw_mtime) if raw_mtime else None
        if before_mtime is not None and not math.isfinite(before_mtime):
            before_mtime = None
    except ValueError:
        before_mtime = None
    data = await run_blocking(
        _recent_pages_payload,
        before_mtime,
        request.query_params.get("before_wiki", ""),
        request.query_params.get("before_slug", ""),
    )
    next_url = None
    if data["next_cursor"]:
        cursor = data["next_cursor"]
        next_url = (
            f"{BASE_PATH}/recent-pages?before_mtime={urlencode(str(cursor['before_mtime']))}"
            f"&before_wiki={urlencode(cursor['before_wiki'])}&before_slug={urlencode(cursor['before_slug'])}"
        )
    return await run_blocking(
        render, request, "recent_pages.html", active_page="home",
        pages=data["pages"], total=data["total"], has_more=data["has_more"], next_url=next_url,
    )


@router.get("/settings/wikis/json")
async def settings_wikis_list(request: Request):
    """JSON-Endpoint für Wiki-Liste (session-geschützt, kein API-Key nötig)."""
    return {"wikis": await run_blocking(list_wikis)}


def _create_web_wiki_bundle(slug: str, name: str, description: str, update_existing: bool) -> bool:
    """Keep the existence check, system pages and metadata in one worker transaction."""
    with wiki_catalog_transaction():
        root = wiki_path(slug, create=False)
        if root.exists() and not update_existing:
            return False
        root.mkdir(parents=True, exist_ok=True)
        if not (root / "index.md").exists():
            (root / "index.md").write_text(
                f"{build_bundle_index_frontmatter(name, description)}\n# {name}\n\n> Wiki-Index von **{name}**.\n",
                encoding="utf-8",
            )
            (root / "log.md").write_text(
                f"# Wiki-Aktivitätslogbuch\n\n## {date.today().isoformat()}\n"
                f"- **Create**: Wiki '{name}' angelegt\n",
                encoding="utf-8",
            )
        save_wiki_meta(slug, name, description)
        return True


@router.post("/settings/wikis/json")
async def settings_wikis_create(request: Request):
    """JSON-Endpoint für Wiki-Erstellung (session-geschützt)."""
    user = await run_blocking(require_admin, request)
    verify_request_csrf(request, user)
    try:
        data = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"ok": False, "detail": "Ungültiges JSON"})

    name = (data.get("name") or "").strip()
    slug = (data.get("slug") or "").strip()
    description = (data.get("description") or "").strip()

    if not name or not slug:
        return JSONResponse(status_code=400, content={"ok": False, "detail": "Name und Slug sind erforderlich"})

    slug = slugify_wiki(slug)
    if not await run_blocking(_create_web_wiki_bundle, slug, name, description, False):
        return JSONResponse(status_code=409, content={"ok": False, "detail": f"Wiki '{slug}' existiert bereits"})
    await log_action_async(action="wiki_create", details=f"Wiki '{name}' ({slug}) erstellt",
               username=user.get("username"), user_id=user.get("id"), request=request)
    return JSONResponse(status_code=201, content={"ok": True, "slug": slug})


@router.put("/settings/wikis/json/{slug}")
async def settings_wikis_update(slug: str, request: Request):
    """JSON-Endpoint für Wiki-Bearbeitung (session-geschützt)."""
    user = await run_blocking(require_admin, request)
    verify_request_csrf(request, user)
    try:
        data = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"ok": False, "detail": "Ungültiges JSON"})

    new_name = (data.get("name") or "").strip()
    new_slug = (data.get("slug") or slug).strip()
    description = (data.get("description") or "").strip()

    if not new_name:
        return JSONResponse(status_code=400, content={"ok": False, "detail": "Name ist erforderlich"})

    new_slug = slugify_wiki(new_slug)
    result, _, _ = await run_blocking(update_wiki_bundle, slug, new_slug, new_name, description)
    if result == "missing":
        return JSONResponse(status_code=404, content={"ok": False, "detail": f"Wiki '{slug}' nicht gefunden"})
    if result == "conflict":
        return JSONResponse(status_code=409, content={"ok": False, "detail": f"Slug '{new_slug}' bereits vergeben"})

    if new_slug != slug:
        await log_action_async(action="wiki_rename", details=f"Wiki '{slug}' → '{new_slug}' umbenannt",
                   username=user.get("username"), user_id=user.get("id"), request=request)
    else:
        await log_action_async(action="wiki_update", details=f"Wiki '{slug}' aktualisiert",
                   username=user.get("username"), user_id=user.get("id"), request=request)

    return JSONResponse(content={"ok": True, "slug": new_slug})


@router.delete("/settings/wikis/json/{slug}")
async def settings_wikis_delete(slug: str, request: Request):
    """JSON-Endpoint für Wiki-Löschung (session-geschützt)."""
    user = await run_blocking(require_admin, request)
    verify_request_csrf(request, user)

    if slug == "main":
        return JSONResponse(status_code=400, content={"ok": False, "detail": "Das Hauptwiki kann nicht gelöscht werden"})

    name = await run_blocking(_delete_web_wiki_bundle, slug)
    if name is None:
        return JSONResponse(status_code=404, content={"ok": False, "detail": f"Wiki '{slug}' nicht gefunden"})
    await log_action_async(action="wiki_delete", details=f"Wiki '{name}' ({slug}) gelöscht",
               username=user.get("username"), user_id=user.get("id"), request=request)
    return JSONResponse(content={"ok": True})


def _delete_web_wiki_bundle(slug: str) -> str | None:
    """Read the display name and delete without racing a catalog rename."""
    with wiki_catalog_transaction():
        root = wiki_path(slug, create=False)
        if not root.is_dir():
            return None
        name = next(
            (wiki["name"] for wiki in list_wikis(include_stats=False) if wiki["slug"] == slug),
            slug,
        )
        delete_wiki(slug)
        return name


@router.get("/wikis/new")
async def wiki_new_form(request: Request):
    return await run_blocking(render, request, "wiki_new.html", active_page="wiki_new", error=request.query_params.get("error"))


@router.post("/wikis/new")
async def wiki_new_create(request: Request):
    user = await run_blocking(require_login, request)
    form = await request.form()
    name = (form.get("name") or "").strip()
    description = (form.get("description") or "").strip()
    if not name:
        return redirect(f"{BASE_PATH}/wikis/new?error=Name+ist+erforderlich")
    safe = slugify_wiki(name)
    await run_blocking(_create_web_wiki_bundle, safe, name, description, True)
    await log_action_async(action="wiki_create", details=f"Neues Wiki '{name}' (Slug: {safe}) angelegt", user_id=user["id"], username=user["username"], request=request)
    return redirect(f"{BASE_PATH}/wiki/{safe}/")


@router.get("/wiki/{wiki_name}")
async def wiki_home_no_slash(wiki_name: str, request: Request):
    if wiki_name in ("all", "__all__"):
        return await _render_all_wikis_page(request)
    return redirect(f"{BASE_PATH}/wiki/{urlencode(wiki_name)}/")


@router.get("/wiki/{wiki_name}/")
async def wiki_home(wiki_name: str, request: Request):
    if wiki_name in ("all", "__all__"):
        return await _render_all_wikis_page(request)
    return await _render_page(wiki_name, "index", request)


def _build_all_wikis_payload() -> dict:
    """Build the storage-heavy /wiki/all/ data in a bounded worker."""
    from services.graph import build_multi_graph
    from services.tags import extract_tags

    wikis = list_wikis(include_stats=False)
    wiki_stats = []
    aggregated_pages: list[dict] = []
    global_storage = get_global_storage_counts()
    total_raw = global_storage["raw_count"]
    total_exports = global_storage["export_count"]
    total_pages = 0
    total_words = 0

    mg = build_multi_graph("__all__")
    views = mg.get("views", {})
    magma_summary = {
        "total_nodes": len(mg.get("nodes", [])),
        "total_edges": sum(len(v) for v in views.values()),
        "causal": len(views.get("causal", [])),
        "entity": len(views.get("entity", [])),
        "semantic": len(views.get("semantic", [])),
        "temporal": len(views.get("temporal", [])),
    }

    node_rel_counts: dict[str, dict[str, int]] = {}
    for rel, view_edges in views.items():
        for edge in view_edges:
            for endpoint in (edge.get("from"), edge.get("to")):
                if endpoint:
                    bucket = node_rel_counts.setdefault(endpoint, {})
                    bucket[rel] = bucket.get(rel, 0) + 1

    for w in wikis:
        w_slug = w["slug"]
        st = get_wiki_stats(w_slug)
        total_pages += st["page_count"]
        total_words += st["word_count"]
        wiki_stats.append({
            "slug": w_slug,
            "name": w.get("name", w_slug),
            "description": w.get("description", ""),
            "stats": st,
        })
        for p in get_all_wiki_pages(w_slug):
            node_id = f"{w_slug}::{p['slug']}"
            counts = node_rel_counts.get(node_id, {})
            file_data = read_wiki_file(f"{p['slug']}.md", w_slug)
            tags = extract_tags(file_data["content"]) if file_data else []
            mtime = p.get("mtime")
            mod_str = (
                datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
                if isinstance(mtime, (int, float)) and mtime > 0 else ""
            )
            aggregated_pages.append({
                "wiki": w_slug,
                "wiki_name": w.get("name", w_slug),
                "slug": p["slug"],
                "title": p.get("title", p["slug"]),
                "desc": p.get("desc", ""),
                "type": p.get("type", "concept"),
                "tags": tags,
                "modified": mod_str,
                "magma_counts": counts,
                "magma_rels": sorted(counts.keys()),
            })

    aggregated_pages.sort(key=lambda item: (item.get("modified") or "", item.get("title", "").lower()), reverse=True)

    return {
        "wiki_stats": wiki_stats,
        "aggregated_pages": aggregated_pages,
        "total_raw": total_raw,
        "total_exports": total_exports,
        "total_pages": total_pages,
        "total_words": total_words,
        "magma_summary": magma_summary,
    }


async def _render_all_wikis_page(request: Request):
    """Render the all-wikis overview without blocking the event loop."""
    data = await run_blocking(_build_all_wikis_payload)
    return await run_blocking(
        render,
        request, "all_wikis.html",
        wiki="all",
        active_page="index",
        **data,
    )


def _prepare_page_metadata(
    wiki_name: str,
    wiki_root: Path,
    bundle_path: str,
    raw_content: str,
    is_system_page: bool,
) -> tuple[list[dict], list[str], dict | None, list[str]]:
    """Compute page catalog, missing wikilinks, OKF assessment, and tags in one worker call."""
    wiki_pages = get_all_wiki_pages(wiki_name)
    all_page_slugs = {p["slug"] for p in wiki_pages}
    for sys_slug in ("index", "log", "ingestlater"):
        if (wiki_root / f"{sys_slug}.md").exists():
            all_page_slugs.add(sys_slug)
    wikilinks_slugs = set(
        extract_links_from_content(raw_content, bundle_path, bundle_root=wiki_root)
    )
    existing_bundle_links = _existing_bundle_link_slugs(raw_content, bundle_path, wiki_root)
    missing_links = sorted(wikilinks_slugs - all_page_slugs - existing_bundle_links)

    from services.okf import assess_concept, load_okf_frontmatter
    is_okf_concept = False
    if not is_system_page:
        try:
            concept_metadata = load_okf_frontmatter(raw_content).metadata
            concept_type = concept_metadata.get("type") if isinstance(concept_metadata, dict) else None
            is_okf_concept = isinstance(concept_type, str) and bool(concept_type.strip())
        except Exception:
            # Ordinary Markdown and malformed documents remain readable; only
            # parsed OKF concepts receive trust/lifecycle indicators.
            is_okf_concept = False
    okf_assessment = None if not is_okf_concept else assess_concept(
        raw_content, bundle_root=wiki_root, wiki=wiki_name, source_path=bundle_path
    )

    from services.tags import extract_tags
    page_tags = extract_tags(raw_content)
    return wiki_pages, missing_links, okf_assessment, page_tags


async def _render_page(wiki_name: str, page_name: str, request: Request):
    page_name = re.sub(r"\.md$", "", page_name)
    if wiki_name in ("all", "__all__"):
        if page_name == "index":
            return await _render_all_wikis_page(request)
        for w in await run_blocking(list_wikis, include_stats=False):
            candidate = await run_blocking(read_wiki_file, f"{page_name}.md", w["slug"])
            if candidate:
                wiki_name = w["slug"]
                break
        else:
            abort(404, f"Seite '{page_name}' in keinem Wiki gefunden.")
    data = await run_blocking(read_wiki_file, f"{page_name}.md", wiki_name)
    if not data:
        if page_name == "ingestlater":
            file_path = await run_blocking(wiki_path, wiki_name)
            file_path = file_path / "ingestlater.md"
            template = (
                "# Ingest Later\n\n"
                "> Liste von URLs und Text-Schnipseln, die später ins Wiki eingepflegt werden sollen.\n\n"
                "## [LINK] Gemerkte URLs\n\n"
                "## [NOTE] Gemerkte Texte und Notizen\n\n"
            )
            await run_blocking(file_path.write_text, template, encoding="utf-8")
            await run_sync_async(wiki_name)
            data = await run_blocking(read_wiki_file, "ingestlater.md", wiki_name)
        else:
            abort(404, f"Seite '{page_name}' nicht im Wiki '{wiki_name}' gefunden.")

    # Keep only aggregate, local readership data; never persist request content.
    # Fire-and-forget so analytics I/O never delays wiki page rendering.
    from services.quality import record_usage
    asyncio.create_task(run_blocking(record_usage, wiki_name, page_name, "web"))

    wiki_root = await run_blocking(wiki_path, wiki_name, create=False)
    bundle_path = Path(data["path"]).relative_to(wiki_root.relative_to(PROJECT_ROOT)).as_posix()

    reserved_basename = Path(bundle_path).name.casefold()
    is_index = reserved_basename == "index.md"
    is_log = reserved_basename == "log.md"
    is_system_page = reserved_basename in {"index.md", "log.md", "ingestlater.md"}

    raw_content = data["content"]
    if is_log:
        first_h2 = re.search(r"^##\s+\d{4}-\d{2}-\d{2}", raw_content, re.MULTILINE)
        if first_h2:
            header_part = raw_content[:first_h2.start()]
            body_part = raw_content[first_h2.start():]
            matches = list(re.finditer(r"^##\s+\d{4}-\d{2}-\d{2}", body_part, re.MULTILINE))
            log_entries = []
            for i, m in enumerate(matches):
                start = m.start()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(body_part)
                log_entries.append(body_part[start:end].strip())
            log_entries.reverse()
            raw_content = header_part + "\n\n" + "\n\n".join(log_entries)

    async def _fetch_magma() -> dict[str, list[dict]]:
        if is_log:
            return {}
        try:
            from services.magma_retrieval import get_page_magma_relations
            return await run_blocking(get_page_magma_relations, wiki_name, data["slug"])
        except Exception:
            return {}

    (wiki_pages, missing_links, okf_assessment, page_tags), html_content, trails, magma_relations = await asyncio.gather(
        run_blocking(_prepare_page_metadata, wiki_name, wiki_root, bundle_path, data["content"], is_system_page),
        run_blocking(render_markdown, raw_content, page_name, wiki_name),
        run_blocking(get_wiki_trails, wiki_name),
        _fetch_magma(),
    )

    # Give every concept page a lightweight, deterministic path through its
    # wiki. This makes pages discoverable even when ingested source pages have
    # no semantic links of their own, without building the expensive graph on
    # every page request.
    page_navigation = None
    current_page_index = next(
        (i for i, page in enumerate(wiki_pages) if page["slug"] == data["slug"]),
        None,
    )
    if current_page_index is not None and len(wiki_pages) > 1:
        page_navigation = {
            "previous": wiki_pages[current_page_index - 1] if current_page_index > 0 else None,
            "next": wiki_pages[current_page_index + 1] if current_page_index + 1 < len(wiki_pages) else None,
            "position": current_page_index + 1,
            "total": len(wiki_pages),
        }

    # Page Title Extraktion
    page_title = data.get("title")
    if not page_title:
        fm_match = re.search(r"^---\s*\n(.*?)\n---", data["content"], re.DOTALL)
        if fm_match:
            try:
                import yaml
                from services.okf import load_okf_yaml
                fm_data = load_okf_yaml(fm_match.group(1))
                if isinstance(fm_data, dict) and fm_data.get("title"):
                    page_title = str(fm_data["title"]).strip()
            except Exception:
                pass
    if not page_title:
        h1_match = re.search(r"^#\s+(.+)$", raw_content, re.MULTILINE)
        if h1_match:
            page_title = h1_match.group(1).strip()
        else:
            page_title = data["name"].replace("-", " ").capitalize()

    # Stellen sicher, dass jede Seite eine H1 Überschrift hat
    if not re.search(r"<h1[^>]*>", html_content, re.IGNORECASE):
        html_content = f'<h1 class="text-3xl font-bold mb-4 pb-2 border-b border-border text-primary">{page_title}</h1>\n' + html_content

    source_path = None
    fm_match = re.search(r"^---\s*\n(.*?)\n---", data["content"], re.DOTALL)
    if fm_match:
        for line in fm_match.group(1).split("\n"):
            if line.startswith("source:"):
                source_path = line.split(":", 1)[1].strip()
                break

    trail_info = None
    for trail in trails:
        slugs_only = [item[1] for item in trail["path"]]
        if data["slug"] in slugs_only:
            idx = slugs_only.index(data["slug"])
            prev_item = trail["path"][idx - 1] if idx > 0 else None
            next_item = trail["path"][idx + 1] if idx < len(trail["path"]) - 1 else None
            trail_info = {
                "title": trail["title"],
                "slug": trail["slug"],
                "prev": prev_item,
                "next": next_item,
                "index": idx + 1,
                "total": len(trail["path"]),
            }
            break

    return await run_blocking(
        render,
        request, "page.html",
        wiki=wiki_name,
        active_page=page_name,
        page_title=page_title,
        content=html_content,
        is_index=is_index,
        is_log=is_log,
        wikilinks_missing=missing_links,
        page_navigation=page_navigation,
        show_source=bool(source_path),
        source_path=source_path,
        raw_page_name=data["concept_id"],
        page_route_path="/".join(quote(part, safe="") for part in data["concept_id"].split("/")),
        edit_page_url=(
            f"{BASE_PATH}/edit?filename={quote(data['concept_id'], safe='')}&folder=wiki"
            f"&wiki={quote(wiki_name, safe='')}"
        ),
        is_system_page=is_system_page,
        magma_relations=magma_relations,
        success_msg=request.query_params.get("success_msg"),
        error_msg=request.query_params.get("error_msg"),
        trail_info=trail_info,
        page_tags=page_tags,
        okf_assessment=okf_assessment,
    )


_EXPORT_CSS = """\
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI','Cantarell','Noto Sans',Roboto,'Helvetica Neue',Arial,sans-serif;line-height:1.6;color:#1a1a2e;background:#f8f9fa;padding:2rem;max-width:900px;margin:0 auto}
h1,h2,h3,h4{color:#16213e;margin-top:1.5em;margin-bottom:.5em}
h1{border-bottom:2px solid #0f3460;padding-bottom:.3em}
h2{border-bottom:1px solid #e2e8f0;padding-bottom:.2em}
a{color:#0f3460;text-decoration:none}
a:hover{text-decoration:underline}
pre{background:#1e293b;color:#e2e8f0;padding:1rem;border-radius:8px;overflow-x:auto;font-size:.9em;margin:1em 0}
code{background:#e2e8f0;padding:.15em .35em;border-radius:4px;font-size:.9em}
pre code{background:transparent;padding:0;color:inherit}
blockquote{border-left:4px solid #0f3460;margin:1em 0;padding:.5em 1em;background:#fff;border-radius:0 8px 8px 0}
img{max-width:100%;height:auto;border-radius:8px}
table{border-collapse:collapse;width:100%;margin:1em 0}
th,td{border:1px solid #e2e8f0;padding:.5em .75em;text-align:left}
th{background:#0f3460;color:#fff}
ul,ol{margin:.5em 0 .5em 1.5em}
.meta{color:#64748b;font-size:.85em;margin-bottom:1.5em;padding-bottom:1em;border-bottom:1px solid #e2e8f0}
.tags{display:flex;gap:.5em;flex-wrap:wrap;margin-bottom:1em}
.tag{background:#e2e8f0;color:#0f3460;padding:.15em .6em;border-radius:99px;font-size:.8em}
"""


@router.get("/wiki/{wiki_name}/{page_name:path}/export")
async def wiki_export(wiki_name: str, page_name: str, request: Request):
    return await run_blocking(_wiki_export_sync, wiki_name, page_name, request)


def _wiki_export_sync(wiki_name: str, page_name: str, request: Request):
    user = require_login(request)
    from core.file_locks import lock_path
    from core.config import _atomic_write
    page_name = re.sub(r"\.md$", "", page_name)
    page_data = read_wiki_file(f"{page_name}.md", wiki_name)
    if not page_data:
        abort(404, f"Seite '{page_name}' existiert nicht.")
    src_file = (PROJECT_ROOT / page_data["path"]).resolve()
    wiki_root = wiki_path(wiki_name, create=False).resolve()
    if not src_file.is_relative_to(wiki_root) or not src_file.is_file():
        abort(404, f"Seite '{page_name}' existiert nicht.")
    export_stem = page_name.replace("/", "__")

    export_format = request.query_params.get("format", "md").lower()
    EXPORT_DIR.mkdir(exist_ok=True)

    try:
        if export_format == "html":
            with lock_path(src_file):
                content_md = src_file.read_text(encoding="utf-8")
            body = re.sub(r"^---.*?---\s*", "", content_md, flags=re.DOTALL)
            title_match = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
            title = title_match.group(1).strip() if title_match else page_name.replace("-", " ").title()

            from services.tags import extract_tags
            tags = extract_tags(content_md)
            tags_html = ""
            if tags:
                tags_html = '<div class="tags">' + "".join(f'<span class="tag">#{t}</span>' for t in tags) + "</div>"

            from services.markdown import render_markdown
            rendered = render_markdown(body, page_name=page_name, wiki=wiki_name)
            html = f"""<!DOCTYPE html>
<html lang="de">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} – LLMWikiNG Export</title>
<style>{_EXPORT_CSS}</style>
</head>
<body>
<h1>{title}</h1>
{tags_html}
<div class="meta">Exportiert aus LLMWikiNG · Wiki: {wiki_name} · {datetime.now().strftime('%Y-%m-%d')}</div>
{rendered}
</body>
</html>"""
            dest_file = EXPORT_DIR / f"{wiki_name}__{export_stem}.html"
            with lock_path(dest_file):
                _atomic_write(dest_file, html)
            try:
                append_okf_log("export", page_name, f"HTML exportiert nach {dest_file.relative_to(PROJECT_ROOT)}", wiki_name)
                log_action(action="page_export_html", details=f"Seite '{page_name}' (Wiki: {wiki_name}) als HTML exportiert", user_id=user["id"], username=user["username"], request=request)
            except Exception:
                pass
            success_msg = f"Seite '{page_name}.html' erfolgreich nach output_docs/ exportiert!"
        else:
            dest_file = EXPORT_DIR / f"{wiki_name}__{export_stem}.md"
            with lock_path(src_file):
                content_md = src_file.read_text(encoding="utf-8")
            with lock_path(dest_file):
                _atomic_write(dest_file, content_md)
            try:
                append_okf_log("export", page_name, f"Seite exportiert nach {dest_file.relative_to(PROJECT_ROOT)}", wiki_name)
                log_action(action="page_export", details=f"Seite '{page_name}' (Wiki: {wiki_name}) exportiert nach output_docs/", user_id=user["id"], username=user["username"], request=request)
            except Exception:
                pass
            success_msg = f"Seite '{page_name}.md' erfolgreich nach output_docs/ exportiert!"
        return redirect(f"{BASE_PATH}/wiki/{wiki_name}/{urlencode(page_name)}?success_msg={urlencode(success_msg)}")
    except Exception as e:
        return redirect(f"{BASE_PATH}/wiki/{wiki_name}/{urlencode(page_name)}?error_msg={urlencode(f'Export fehlgeschlagen: {e}')}")


@router.get("/wiki/{wiki_name}/export/bundle")
async def wiki_export_bundle(wiki_name: str, request: Request):
    return await run_blocking(_wiki_export_bundle_sync, wiki_name, request)


def _wiki_export_bundle_sync(wiki_name: str, request: Request):
    user = require_login(request)
    from services.wiki import get_all_wiki_pages
    from core.file_locks import lock_path
    import tempfile

    pages = get_all_wiki_pages(wiki_name)
    if not pages:
        abort(404, f"Keine Seiten im Wiki '{wiki_name}' gefunden.")

    EXPORT_DIR.mkdir(exist_ok=True)
    dest_file = EXPORT_DIR / f"{wiki_name}__bundle.html"
    with lock_path(dest_file):
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=EXPORT_DIR,
                                             prefix=".bundle-", suffix=".tmp", delete=False) as output:
                temp_path = Path(output.name)
                output.write(f"""<!DOCTYPE html>
<html lang="de">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Wiki-Bundle: {wiki_name} – LLMWikiNG Export</title>
<style>{_EXPORT_CSS}
hr{{margin:2rem 0;border:none;border-top:1px solid #e2e8f0}}
</style>
</head>
<body>
<h1>[PKG] Wiki-Bundle: {wiki_name}</h1>
<div class="meta">Exportiert aus LLMWikiNG · {len(pages)} Seiten · {datetime.now().strftime('%Y-%m-%d')}</div>
""")
                for p in pages:
                    slug = p["slug"]
                    fp = wiki_path(wiki_name) / p.get("bundle_path", f"{slug}.md")
                    try:
                        with lock_path(fp):
                            if not fp.is_file():
                                continue
                            content_md = fp.read_text(encoding="utf-8", errors="replace")
                        body = re.sub(r"^---.*?---\s*", "", content_md, flags=re.DOTALL)
                        from services.markdown import render_markdown
                        rendered = render_markdown(body, page_name=p.get("bundle_path", f"{slug}.md").removesuffix(".md"), wiki=wiki_name)
                        from services.tags import extract_tags
                        tags = extract_tags(content_md)
                        tags_html = '<div class="tags">' + "".join(f'<span class="tag">#{t}</span>' for t in tags) + "</div>" if tags else ""
                        output.write(f"""<section id="{slug}">
<h2>{p['title']}</h2>
{tags_html}
{rendered}
<hr class="my-8 border-border">
</section>
""")
                    except Exception:
                        continue
                output.write("</body>\n</html>")
            os.replace(temp_path, dest_file)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
    try:
        log_action(action="bundle_export", details=f"Gesamtes Wiki '{wiki_name}' als HTML-Bundle exportiert ({len(pages)} Seiten)", user_id=user["id"], username=user["username"], request=request)
    except Exception:
        pass
    success_msg = f"Wiki-Bundle '{wiki_name}' erfolgreich nach output_docs/ exportiert! ({len(pages)} Seiten)"
    return redirect(f"{BASE_PATH}/export?success_msg={urlencode(success_msg)}")


@router.get("/wiki/{wiki_name}/{page_name:path}/delete")
async def wiki_delete(wiki_name: str, page_name: str, request: Request):
    user = await run_blocking(require_login, request)
    page_name = re.sub(r"\.md$", "", page_name)
    if Path(page_name).name.casefold() in {"index", "log", "ingestlater"}:
        abort(403, "System-Dateien können nicht gelöscht werden.")
    page_data = await run_blocking(read_wiki_file, f"{page_name}.md", wiki_name)
    if not page_data:
        abort(404, f"Seite '{page_name}' existiert nicht.")
    src_file = await run_blocking(lambda: (PROJECT_ROOT / page_data["path"]).resolve())
    wiki_root = await run_blocking(lambda: wiki_path(wiki_name, create=False).resolve())
    if not src_file.is_relative_to(wiki_root):
        abort(404, f"Seite '{page_name}' existiert nicht.")

    try:
        if not await run_blocking(_delete_wiki_page_file, src_file):
            abort(404, f"Seite '{page_name}' existiert nicht.")
        try:
            await run_blocking(append_okf_log, "delete", page_name, "Seite gelöscht", wiki_name)
            await log_action_async(action="page_delete", details=f"Seite '{page_name}' (Wiki: {wiki_name}) gelöscht", user_id=user["id"], username=user["username"], request=request)
        except Exception:
            pass
        await run_sync_async(wiki_name)
        success_msg = f"Seite '{page_name}.md' erfolgreich gelöscht."
        return redirect(f"{BASE_PATH}/wiki/{wiki_name}/?sync_status={urlencode(success_msg)}")
    except Exception as e:
        return redirect(f"{BASE_PATH}/wiki/{wiki_name}/{urlencode(page_name)}?error_msg={urlencode(f'Löschen fehlgeschlagen: {e}')}")


def _delete_wiki_page_file(src_file: Path) -> bool:
    """Check and unlink a wiki page under its shared file lock."""
    from core.file_locks import lock_path

    with lock_path(src_file):
        if not src_file.is_file():
            return False
        src_file.unlink()
        return True


@router.get("/raw")
async def raw_list(request: Request):
    return await run_blocking(_raw_list_sync, request)


def _raw_list_sync(request: Request):
    wiki = request.query_params.get("wiki") or _default_wiki()
    files = []
    if RAW_DIR.exists():
        raw_root = RAW_DIR.resolve()
        for f in sorted(RAW_DIR.rglob("*")):
            if not f.is_file() or f.name == ".gitkeep" or any(part.startswith(".") for part in f.relative_to(RAW_DIR).parts):
                continue
            try:
                if not f.resolve().is_relative_to(raw_root):
                    continue
                stat = f.stat()
            except OSError:
                continue
            relative_name = f.relative_to(RAW_DIR).as_posix()
            size_kb = stat.st_size / 1024
            size_formatted = f"{size_kb:.1f} KB" if size_kb >= 1 else f"{stat.st_size} Bytes"
            mtime_formatted = datetime.fromtimestamp(stat.st_mtime, tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
            wiki_slug = find_wiki_slug_for_raw(f.name, wiki)
            files.append({
                "name": relative_name,
                "size_formatted": size_formatted,
                "mtime_formatted": mtime_formatted,
                "wiki_slug": wiki_slug,
            })
    return render(request, "raw_list.html", active_page="raw_list", files=files, wiki=wiki)


@router.get("/raw/{filename:path}")
async def raw_page(filename: str, request: Request):
    return await run_blocking(_raw_page_sync, filename, request)


def _raw_page_sync(filename: str, request: Request):
    wiki = request.query_params.get("wiki") or _default_wiki()
    relative = Path(filename)
    if relative.is_absolute() or not relative.parts or any(part in (".", "..") for part in relative.parts):
        abort(404, "Rohdatei wurde nicht gefunden.")
    raw_root = RAW_DIR.resolve()
    filepath = (raw_root / relative).resolve()
    if not filepath.is_relative_to(raw_root) or not filepath.is_file():
        # Preserve the legacy wiki-root lookup for a single filename only.
        if len(relative.parts) != 1:
            abort(404, f"Rohdatei '{filename}' wurde nicht gefunden.")
        wiki_root = wiki_path(wiki, create=False).resolve()
        wiki_filepath = (wiki_root / relative).resolve()
        if not wiki_filepath.is_relative_to(wiki_root) or not wiki_filepath.is_file():
            abort(404, f"Rohdatei '{filename}' wurde nicht gefunden.")
        filepath = wiki_filepath

    download_requested = request.query_params.get("download", "0") == "1"
    is_text = is_text_file(filename)

    if download_requested or not is_text:
        return FileResponse(str(filepath), filename=filepath.name, media_type="application/octet-stream")

    try:
        content = filepath.read_text(encoding="utf-8", errors="replace")
        stat = filepath.stat()
        size_kb = stat.st_size / 1024
        size_formatted = f"{size_kb:.1f} KB" if size_kb >= 1 else f"{stat.st_size} Bytes"
        mtime_formatted = datetime.fromtimestamp(stat.st_mtime, tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
        wiki_slug = find_wiki_slug_for_raw(filename, wiki)
        return render(
            request, "raw_view.html",
            active_page="raw_list",
            filename=filename, content=content,
            size_formatted=size_formatted, mtime_formatted=mtime_formatted,
            wiki_slug=wiki_slug, is_text=True, wiki=wiki,
        )
    except Exception as e:
        abort(500, f"Fehler beim Lesen der Datei: {e}")


@router.get("/pending")
async def pending_list(request: Request):
    files = await run_blocking(get_pending_files, "all")
    return await run_blocking(render,
        request, "pending_list.html",
        active_page="pending_list",
        files=files,
        success_msg=request.query_params.get("success_msg"),
        error_msg=request.query_params.get("error_msg"),
    )


@router.get("/pending/ingest/{filename}")
async def pending_ingest_single(filename: str, request: Request):
    wiki = slugify_wiki(request.query_params.get("wiki") or "main")
    pending = await run_blocking(get_pending_files, wiki)
    item = next((entry for entry in pending if entry["name"] == filename), None)
    if not item:
        abort(404, f"Datei '{filename}' nicht im raw/ Ordner gefunden.")
    filepath = RAW_DIR / item["name"]

    try:
        backend = os.environ.get("LLM_BACKEND", "ollama")
        env = os.environ.copy()
        env["LLM_BACKEND"] = backend
        env["WIKI_DIR"] = str(await run_blocking(wiki_path, wiki))
        env["RAW_DIR"] = str(RAW_DIR)
        env["PROJECT_ROOT"] = str(PROJECT_ROOT)
        from services.sources import archive_ingest_source
        source_name = item.get("source_name", filename)
        env["INGEST_SOURCE_TITLE"] = source_name
        env["INGEST_SOURCE_RESOURCE"] = await run_blocking(
            archive_ingest_source, filepath, wiki, display_name=source_name,
        )
        result = await run_ingest_async(filepath, timeout=120, env=env)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"Ingest fehlgeschlagen (Exitcode {result.returncode})")

        try:
            if await run_blocking(filepath.exists) and await run_blocking(filepath.is_file):
                await run_blocking(filepath.unlink)
        except Exception:
            pass

        await run_sync_async(wiki)
        success_msg = f"Datei '{filename}' wurde erfolgreich ingestiert!"
        return redirect(f"{BASE_PATH}/pending?success_msg={urlencode(success_msg)}")
    except Exception as e:
        return redirect(f"{BASE_PATH}/pending?error_msg={urlencode(f'Fehler beim Ingest von {filename}: {e}')}")


@router.get("/pending/delete/{filename}")
async def pending_delete_single(filename: str, request: Request):
    return await run_blocking(_pending_delete_single_sync, filename, request)


def _pending_delete_single_sync(filename: str, request: Request):
    user = require_login(request)
    from core.file_locks import lock_path
    raw_root = RAW_DIR.resolve()
    filepath = (raw_root / filename).resolve()
    if not filepath.is_relative_to(raw_root):
        return redirect(f"{BASE_PATH}/pending?error_msg=" + urlencode("Ungültiger Rohdateipfad."))
    try:
        with lock_path(filepath):
            if not filepath.is_file():
                return redirect(f"{BASE_PATH}/pending?error_msg=" + urlencode(f"Datei '{filename}' nicht gefunden."))
            filepath.unlink()
        log_action(
            action="pages_delete",
            details=f"Rohdatei aus Pending Ingest gelöscht: '{filename}'",
            username=user.get("username"),
            user_id=user.get("id"),
            request=request
        )
        success_msg = f"Datei '{filename}' wurde gelöscht!"
        return redirect(f"{BASE_PATH}/pending?success_msg={urlencode(success_msg)}")
    except Exception as e:
        return redirect(f"{BASE_PATH}/pending?error_msg={urlencode(f'Fehler beim Löschen von {filename}: {e}')}")



@router.get("/pending/ingest-all")
async def pending_ingest_all(request: Request):
    files = await run_blocking(get_pending_files, "all")
    if not files:
        return redirect(f"{BASE_PATH}/pending?error_msg=" + urlencode("Keine ausstehenden Dateien zum Ingestieren gefunden."))

    success_count = 0
    errors = []
    backend = os.environ.get("LLM_BACKEND", "ollama")
    synced_wikis: set[str] = set()

    for file in files:
        filename = file["name"]
        wiki = file.get("wiki", "main")
        filepath = RAW_DIR / filename
        try:
            env = os.environ.copy()
            env["LLM_BACKEND"] = backend
            env["WIKI_DIR"] = str(await run_blocking(wiki_path, wiki))
            env["RAW_DIR"] = str(RAW_DIR)
            env["PROJECT_ROOT"] = str(PROJECT_ROOT)
            from services.sources import archive_ingest_source
            source_name = file.get("source_name", filename)
            env["INGEST_SOURCE_TITLE"] = source_name
            env["INGEST_SOURCE_RESOURCE"] = await run_blocking(
                archive_ingest_source, filepath, wiki, display_name=source_name,
            )
            result = await run_ingest_async(filepath, timeout=120, env=env)
            if result.returncode == 0:
                success_count += 1
                synced_wikis.add(wiki)
                try:
                    if await run_blocking(filepath.exists) and await run_blocking(filepath.is_file):
                        await run_blocking(filepath.unlink)
                except Exception:
                    pass
            else:
                errors.append(f"{filename}: {result.stderr.strip()}")
        except Exception as e:
            errors.append(f"{filename}: {e}")

    for wiki in synced_wikis:
        await run_sync_async(wiki)

    if success_count > 0:
        msg = f"{success_count} Datei(en) erfolgreich ingestiert!"
        if errors:
            msg += f" (Fehler bei: {', '.join(errors)})"
        return redirect(f"{BASE_PATH}/pending?success_msg={urlencode(msg)}")
    err_msg = f"Ingest fehlgeschlagen: {'; '.join(errors)}"
    return redirect(f"{BASE_PATH}/pending?error_msg={urlencode(err_msg)}")


@router.get("/export")
async def export_list(request: Request):
    return await run_blocking(_export_list_sync, request)


def _export_list_sync(request: Request):
    files = []
    if EXPORT_DIR.exists():
        for f in sorted(EXPORT_DIR.iterdir()):
            if f.is_file() and f.name != ".gitkeep":
                stat = f.stat()
                size_kb = stat.st_size / 1024
                size_formatted = f"{size_kb:.1f} KB" if size_kb >= 1 else f"{stat.st_size} Bytes"
                mtime_formatted = datetime.fromtimestamp(stat.st_mtime, tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
                files.append({"name": f.name, "size_formatted": size_formatted, "mtime_formatted": mtime_formatted})
    return render(request, "export_list.html", active_page="export_list", files=files, wikis=list_wikis(include_stats=False))


@router.get("/export/{filename}")
async def export_view(filename: str, request: Request):
    return await run_blocking(_export_view_sync, filename, request)


def _export_view_sync(filename: str, request: Request):
    filepath = EXPORT_DIR / filename
    if not filepath.exists() or not filepath.is_file():
        abort(404, f"Exportiertes Dokument '{filename}' wurde nicht gefunden.")

    download_requested = request.query_params.get("download", "0") == "1"
    is_markdown = filename.lower().endswith(".md")

    if download_requested:
        return FileResponse(str(filepath), filename=filename, media_type="application/octet-stream")

    try:
        content = filepath.read_text(encoding="utf-8", errors="replace")
        stat = filepath.stat()
        size_kb = stat.st_size / 1024
        size_formatted = f"{size_kb:.1f} KB" if size_kb >= 1 else f"{stat.st_size} Bytes"
        mtime_formatted = datetime.fromtimestamp(stat.st_mtime, tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
        content_html = render_markdown(content) if is_markdown else ""
        return render(
            request, "export_view.html",
            active_page="export_list",
            filename=filename, content=content, content_html=content_html,
            size_formatted=size_formatted, mtime_formatted=mtime_formatted,
            is_markdown=is_markdown,
        )
    except Exception as e:
        abort(500, f"Fehler beim Lesen des Dokuments: {e}")


@router.get("/tags")
async def tags_page(request: Request):
    wiki = request.query_params.get("wiki") or _default_wiki()
    tag_filter = request.query_params.get("tag", "").strip()
    from services.tags import get_tag_cloud, get_pages_by_tag, get_all_tags_aggregated
    tag_cloud, tag_stats, wikis = await asyncio.gather(
        run_blocking(get_tag_cloud, wiki),
        run_blocking(get_all_tags_aggregated, wiki),
        run_blocking(list_wikis, include_stats=False),
    )
    max_count = max((t["count"] for t in tag_cloud), default=1)

    if tag_filter:
        tagged_pages = await run_blocking(get_pages_by_tag, tag_filter, wiki)
        def _sort_key(p):
            return 0 if tag_filter.lower() in p["title"].lower() else 1
        tagged_pages.sort(key=_sort_key)
        return await run_blocking(render, request, "tags.html", active_page="tags", wiki=wiki, wikis=wikis,
                      tag_filter=tag_filter, tagged_pages=tagged_pages,
                      tag_cloud=tag_cloud, max_count=max_count, tag_stats=tag_stats, page_tags=None)

    return await run_blocking(render, request, "tags.html", active_page="tags", wiki=wiki, wikis=wikis,
                  tag_filter=None, tagged_pages=[], tag_cloud=tag_cloud,
                  max_count=max_count, tag_stats=tag_stats, page_tags=None)


@router.get("/graph")
async def graph_page(request: Request):
    wiki = request.query_params.get("wiki") or _default_wiki()
    wikis = await run_blocking(list_wikis, include_stats=False)
    return await run_blocking(render, request, "graph.html", active_page="graph", wiki=wiki, wikis=wikis)


@router.get("/graph/data")
async def graph_data(request: Request):
    from fastapi.responses import JSONResponse

    wiki = request.query_params.get("wiki") or _default_wiki()
    if wiki == "__all__":
        return JSONResponse(await run_blocking(build_graph_data_all))
    return JSONResponse(await run_blocking(build_graph_data, wiki))


@router.get("/graph/data/paginated")
async def graph_data_paginated(request: Request):
    """Paginierter Graph-Endpunkt für Lazy-Loading im Frontend.

    Query-Parameter:
        wiki: Wiki-Name.
        page: Null-basierter Seitenindex (default 0).
        page_size: Knoten pro Seite (default 200, max 1000).
        tag: Optionaler Tag-Filter.
    """
    from fastapi.responses import JSONResponse

    wiki = request.query_params.get("wiki") or _default_wiki()
    try:
        page = int(request.query_params.get("page", 0))
    except ValueError, TypeError:
        page = 0
    try:
        page_size = min(max(1, int(request.query_params.get("page_size", 200))), 1000)
    except ValueError, TypeError:
        page_size = 200
    tag = request.query_params.get("tag", "") or None
    return JSONResponse(
        await run_blocking(
            build_graph_data_paginated,
            wiki, page=page, page_size=page_size, tag_filter=tag,
        )
    )


@router.get("/ingest")
async def ingest_get(request: Request):
    wiki = request.query_params.get("wiki") or _default_wiki()
    await run_blocking(_wiki_root_or_404, wiki)
    wikis = await run_blocking(list_wikis, include_stats=False)
    return await run_blocking(render,
        request, "ingest.html",
        active_page="ingest", wiki=wiki,
        wikis=wikis,
        success_msg=None, error_msg=None, new_slug=None, new_slugs=[], is_later=False,
    )


@router.post("/ingest/context")
async def ingest_related_context(request: Request):
    """Prepare bounded related-page context and a safe consolidation prompt."""
    verify_request_csrf(request, await run_blocking(require_login, request))
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("JSON object required")
        wiki = slugify_wiki(str(payload.get("wiki") or _default_wiki()))
        root = await run_blocking(_wiki_root_or_404, wiki)
        query = str(payload.get("query") or "").strip()[:1000]
        page_ids = payload.get("slugs") or []
        if isinstance(page_ids, str):
            page_ids = [page_ids]
        if not isinstance(page_ids, list) or len(page_ids) > 5:
            raise ValueError("slugs must contain at most five page IDs")
        if page_ids:
            from core.paths import safe_page_path
            from services.okf import load_okf_frontmatter
            excerpts = []
            for page_id in page_ids:
                path = await run_blocking(safe_page_path, wiki, str(page_id), create_parents=False)
                if not await run_blocking(path.is_file):
                    raise ValueError(f"Page not found: {page_id}")
                stat = await run_blocking(path.stat)
                if stat.st_size > 512 * 1024:
                    from services.magma_retrieval import read_context_prefix
                    text = await run_blocking(read_context_prefix, path, 512 * 1024)
                else:
                    text = await run_blocking(path.read_text, encoding="utf-8", errors="replace")
                post = await run_blocking(load_okf_frontmatter, text)
                excerpts.append(f"{post.metadata.get('title') or page_id}\n{post.content[:1800]}")
            query = (query + "\n" + "\n".join(excerpts)).strip()[:4000]
        if not query:
            raise ValueError("Provide a query or an ingested page slug")
        from services.magma_retrieval import pack_context_for_query
        packed = await pack_context_for_query(
            wiki, query, max_tokens=2400, hops=1, limit=8,
            exclude_slugs={str(value) for value in page_ids},
        )
        new_pages = ", ".join(str(value) for value in page_ids) or "the ingested page"
        related = [item for item in packed.get("pages", []) if item.get("slug") not in page_ids]
        related_lines = "\n".join(
            f"- {item['title']} (`{item['wiki']}/{item['slug']}`)" for item in related
        ) or "- No close matches were found; do not invent links."
        packed["related_prompt"] = (
            f"Consolidate the newly ingested page(s) {new_pages} in wiki '{wiki}' with relevant existing knowledge.\n"
            "Read the complete new page, every suggested existing page, and the source records needed for any factual change. "
            "Update an existing page only when the archived evidence supports the update; preserve dates, provenance, and conflicting claims. "
            "Add reciprocal Markdown links where they clarify the relationship. Do not copy excerpts as facts without checking their cited sources, "
            "do not invent citations, and leave uncertain contradictions for human review. After edits, read changed pages back, run lint, and sync.\n\n"
            f"Candidate existing pages:\n{related_lines}\n\n"
            f"Use the following bounded retrieval as navigation context, not as a substitute for reading cited originals:\n\n"
            f"{packed['context_markdown']}"
        )
        packed["pages"] = related
        return packed
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/ingest")
async def ingest_post(request: Request):
    success_msg = None
    error_msg = None
    new_slug = None
    new_slugs: list[str] = []
    is_later = False
    
    form = await request.form()
    user = await run_blocking(require_login, request)
    wiki = (form.get("wiki") or request.query_params.get("wiki") or _default_wiki())
    wiki_root = await run_blocking(_wiki_root_or_404, wiki)
    ingest_type = form.get("type")
    backend = form.get("backend", "ollama")

    temp_dir = SCRATCH_DIR
    await run_blocking(temp_dir.mkdir, exist_ok=True)
    title = (form.get("title") or "").strip()

    filepath = None
    orig_filename = None
    archive_temp = None
    prepared_env = {}

    try:
        if ingest_type == "url_later":
            url = (form.get("url") or "").strip()
            if not url:
                raise ValueError("URL darf nicht leer sein.")
            await run_blocking(save_to_ingestlater, "url", title, url, wiki)
            await log_action_async(action="ingest_save_later", details=f"URL zur späteren Verarbeitung gespeichert: '{title}' → {url} (Wiki: {wiki})", username=user.get("username"), user_id=user.get("id"), request=request)
            success_msg = "URL erfolgreich in ingestlater.md gespeichert!"
            is_later = True

        elif ingest_type == "text_later":
            content = (form.get("content") or "").strip()
            if not title or not content:
                raise ValueError("Titel und Inhalt dürfen nicht leer sein.")
            await run_blocking(save_to_ingestlater, "text", title, content, wiki)
            await log_action_async(action="ingest_save_later", details=f"Text zur späteren Verarbeitung gespeichert: '{title}' ({len(content)} Zeichen, Wiki: {wiki})", username=user.get("username"), user_id=user.get("id"), request=request)
            success_msg = "Text erfolgreich in ingestlater.md gespeichert!"
            is_later = True

        elif ingest_type == "url":
            from services.sources import (
                archive_ingest_source, build_ingest_sources_json, fetch_webpage,
            )
            url = (form.get("url") or "").strip()
            if not url:
                raise ValueError("URL darf nicht leer sein.")
            webpage = await run_blocking(fetch_webpage, url)
            title = title or webpage["title"]
            filepath = temp_dir / f"web-ingest-{uuid4().hex}.md"
            archive_temp = temp_dir / f"web-source-{uuid4().hex}.html"
            await run_blocking(filepath.write_text, f"# {title}\n\n{webpage['content']}\n", encoding="utf-8")
            await run_blocking(archive_temp.write_bytes, webpage["raw_bytes"])
            prepared_env.update({"WIKI_DIR": str(wiki_root), "RAW_DIR": str(RAW_DIR), "PROJECT_ROOT": str(PROJECT_ROOT)})
            prepared_env["LLM_BACKEND"] = "none"
            archive_resource = await run_blocking(archive_ingest_source, archive_temp, wiki, display_name=title)
            prepared_env["INGEST_SOURCE_TITLE"] = title
            prepared_env["INGEST_SOURCE_RESOURCE"] = archive_resource
            prepared_env["INGEST_SOURCES_JSON"] = build_ingest_sources_json(url, webpage["url"], title, archive_resource)
            orig_filename = f"{title}.html"

        elif ingest_type == "text":
            content = (form.get("content") or "").strip()
            if not title or not content:
                raise ValueError("Titel und Inhalt dürfen nicht leer sein.")
            safe_title = title.lower().replace(" ", "-").replace("/", "-")
            safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", safe_title) + f"-{uuid4().hex}.md"
            orig_filename = f"{title}.md"
            filepath = temp_dir / safe_name
            if not content.startswith("#"):
                content = f"# {title}\n\n{content}"
            await run_blocking(filepath.write_text, content, encoding="utf-8")

        elif ingest_type == "file":
            upload = form.get("file")
            if not isinstance(upload, (StarletteUploadFile, FastAPIUploadFile)) or not getattr(upload, "filename", None):
                raise ValueError("Keine Datei ausgewählt.")
            orig_filename = upload.filename
            safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", orig_filename)
            filepath = temp_dir / f"upload-{uuid4().hex}-{safe_name}"
            await run_blocking(filepath.write_bytes, await upload.read())

        elif ingest_type != "url":
            raise ValueError("Ungültiger Ingest-Typ.")

        if filepath is not None:
            from core.config import load_app_config
            from services.wiki import chunk_content, suggest_tags_from_content

            cfg = await run_blocking(load_app_config)
            env = os.environ.copy()
            env["LLM_BACKEND"] = backend
            env["OLLAMA_HOST"] = cfg.get("ollama_host", "http://localhost:11434")
            env["OLLAMA_MODEL"] = cfg.get("ollama_model", "llama3.2:3b")
            env["WIKI_DIR"] = str(wiki_root)
            env["COLLECTION_NAME"] = f"wiki_{wiki}"
            env.update(prepared_env)

            from services.sources import archive_ingest_source, extract_source_text

            raw_text = await run_blocking(extract_source_text, filepath)
            if not env.get("INGEST_SOURCE_RESOURCE"):
                source_resource = await run_blocking(
                    archive_ingest_source, filepath, wiki,
                    display_name=orig_filename or title or Path(filepath).name,
                )
                env["INGEST_SOURCE_RESOURCE"] = source_resource
                env["INGEST_SOURCE_TITLE"] = orig_filename or title or Path(filepath).name

            # Tag-Vorschläge generieren
            suggested_tags = await run_blocking(suggest_tags_from_content, raw_text, wiki)
            if suggested_tags:
                env["SUGGESTED_TAGS"] = ",".join(suggested_tags)

            # Große Texte chunken
            from services.wiki import CHUNK_THRESHOLD
            chunks = await run_blocking(chunk_content, raw_text, title or Path(orig_filename).stem, max_chars=CHUNK_THRESHOLD)

            for chunk_title, chunk_body in chunks:
                chunk_file = temp_dir / f"{slugify_german(chunk_title)}.md"
                chunk_content_text = f"# {chunk_title}\n\n{chunk_body}"
                await run_blocking(chunk_file.write_text, chunk_content_text, encoding="utf-8")

                custom_title = chunk_title
                result = await run_ingest_async(
                    chunk_file,
                    title=custom_title or None,
                    timeout=120,
                    env=env,
                )
                if result.returncode != 0:
                    raise RuntimeError(
                        result.stderr.strip()
                        or f"Ingest fehlgeschlagen für '{chunk_title}' (Exitcode {result.returncode})"
                    )

                current_slug = slugify_german(chunk_title)
                new_slugs.append(current_slug)

                try:
                    await run_blocking(chunk_file.unlink)
                except Exception:
                    pass

            # Aus dem aktuellen Inhalt den Slug ermitteln
            if not title:
                try:
                    h1_match = re.search(r"^#\s+(.+)$", raw_text, re.MULTILINE)
                    if h1_match:
                        title = h1_match.group(1).strip()
                except Exception:
                    pass
            title_to_slug = title or Path(orig_filename).stem
            new_slug = slugify_german(title_to_slug)

            slug_list = ", ".join(new_slugs)
            await log_action_async(
                action="ingest",
                details=f"Ingest: {slug_list} aus '{orig_filename}' ({len(chunks)} Chunk(s), Typ: {ingest_type}, Backend: {backend}, Wiki: {wiki})",
                username=user.get("username"),
                user_id=user.get("id"),
                request=request,
            )
            success_msg = (
                f"Quelle erfolgreich eingespielt! ({len(chunks)} Seite(n): {slug_list})"
                if len(chunks) > 1
                else f"Quelle erfolgreich eingespielt! ({new_slug}.md)"
            )
            await run_sync_async(wiki)

    except Exception as e:
        error_msg = str(e)
    finally:
        if filepath and await run_blocking(filepath.exists):
            try:
                await run_blocking(filepath.unlink)
            except Exception:
                pass
        if archive_temp and await run_blocking(archive_temp.exists):
            await run_blocking(archive_temp.unlink, missing_ok=True)

    return await run_blocking(render,
        request, "ingest.html",
        active_page="ingest", wiki=wiki,
        wikis=await run_blocking(list_wikis),
        success_msg=success_msg, error_msg=error_msg, new_slug=new_slug, is_later=is_later,
        new_slugs=new_slugs,
    )


@router.get("/search/tags-autocomplete")
async def search_tags_autocomplete(request: Request):
    """Gibt passende Tags als JSON für das Autocomplete zurück.

    Query-Parameter: ``q`` = Teilbegriff, ``wiki`` = Wiki-Slug.
    """
    from services.tags import list_all_tags as _list_tags

    q = request.query_params.get("q", "").strip().lower()
    wiki = request.query_params.get("wiki") or _default_wiki()
    limit = 10

    if not q:
        return JSONResponse({"tags": []})

    all_tags = await run_blocking(_list_tags, wiki) if wiki != "all" else []
    matched = [t for t in all_tags if q in t["tag"].lower()]
    matched = matched[:limit]

    return JSONResponse({"tags": matched})


@router.get("/search")
async def search(request: Request):
    wiki = request.query_params.get("wiki") or _default_wiki()
    query = request.query_params.get("q", "").strip()
    tag_filter = request.query_params.get("tag", "").strip()
    include_raw = request.query_params.get("raw") == "1"
    # Keep the indexed result list fast by default. Users may opt into the
    # additional graph context with the WebUI checkbox or ``?magma=1``.
    include_magma = request.query_params.get("magma", "0") == "1"
    results = []
    error = None
    sync_hint = False
    search_time_ms = None
    shards_queried = None

    # Parse tag: and # syntax from query – mehrere Tags werden AND-verknüpft
    from services.search import parse_search_tags
    from services.tags import normalize_tag as _norm_tag
    parsed_query, inline_tags = parse_search_tags(query)
    if parsed_query != query:
        query = parsed_query
    # Alle inline-tags UND den ?tag= Query-Parameter zusammenführen
    active_tag_filters: list[str] = [_norm_tag(t) for t in inline_tags if t]
    if tag_filter and (norm_tf := _norm_tag(tag_filter)):
        if norm_tf not in active_tag_filters:
            active_tag_filters.append(norm_tf)
    # Für Rückwärtskompatibilität: tag_filter auf ersten aktiven Filter setzen
    tag_filter = active_tag_filters[0] if active_tag_filters else ""

    wiki_items = await run_blocking(list_wikis)
    wiki_slugs = [w["slug"] for w in wiki_items] if wiki == "all" else [wiki]
    page_lists = await asyncio.gather(*(run_blocking(get_all_wiki_pages, slug) for slug in wiki_slugs))
    pages_by_wiki = dict(zip(wiki_slugs, page_lists))
    page_count = sum(len(pages) for pages in page_lists)
    sync_states = await asyncio.gather(*(run_blocking(is_sync_needed, slug) for slug in wiki_slugs))
    sync_needed_flag = any(sync_states)

    if query:
        if page_count > 0 and sync_needed_flag:
            sync_hint = True

        # Tag-Filter VOR dem Matrix-Call anwenden (Performance: Plan § 6)
        candidate_slugs: set[str] | None = None
        if active_tag_filters:
            from services.tags import get_pages_by_tag as _get_by_tag
            for _tag in active_tag_filters:
                _tag_pages = await run_blocking(_get_by_tag, _tag, wiki if wiki != "all" else "main")
                _tag_slugs = {p["slug"] for p in _tag_pages}
                if candidate_slugs is None:
                    candidate_slugs = _tag_slugs
                else:
                    candidate_slugs &= _tag_slugs  # AND-Verknüpfung
            if candidate_slugs is not None and not candidate_slugs:
                # Keine Treffer für Tag-Kombination → Matrix-Suche überspringen
                results = []
                raw_mentions_count = 0
                slug_exists = False
                if not results and page_count > 0 and sync_needed_flag:
                    sync_hint = True
                error = None
                # direkt zu render springen
                from services.tags import list_all_tags as _list_tags
                available_tags = await run_blocking(_list_tags, wiki) if wiki != "all" else []
                _tag_filter = tag_filter or ""
                return await run_blocking(render,
                    request, "search.html",
                    active_page="search", wiki=wiki, wikis=wiki_items,
                    query=query, results=results, error=error, sync_hint=sync_hint,
                    page_count=page_count,
                    raw_mentions_count=0,
                    slug_exists=False,
                    available_tags=available_tags, tag_filter=_tag_filter,
                    include_magma=include_magma,
                )

        from core.config import load_app_config
        search_cfg = await run_blocking(load_app_config)
        # Share the configured index/display budgets with MCP while retaining
        # the WebUI's established response shape.
        search_limit = max(1, min(500, int(search_cfg.get("search_result_limit", 60))))
        display_limit = max(1, min(200, int(search_cfg.get("search_display_limit", 40))))
        search_result = await matrix_search(query, wiki, num_results=search_limit)
        search_time_ms = search_result.get("search_time_ms")
        shards_queried = search_result.get("shards_queried")
        if search_result.get("error"):
            if "not found" in search_result.get("error", "").lower() or "timeout" in search_result.get("error", "").lower():
                if wiki == "all":
                    for w in wiki_items:
                        await run_sync_async(w["slug"])
                else:
                    await run_sync_async(wiki)
                search_result = await matrix_search(query, wiki, num_results=search_limit)
                sync_hint = False
            else:
                error = search_result["error"]


        magma_fallback = None
        if not error:
            raw_hits = search_result.get("results", [])
            if not raw_hits and include_magma:
                try:
                    from services.magma_retrieval import adaptive_graph_retrieve
                    magma_fallback = await run_blocking(adaptive_graph_retrieve, query, wiki, 30, 2)
                    raw_hits = magma_fallback.get("results", [])
                except Exception:
                    raw_hits = []
            for r in raw_hits[:display_limit]:
                # Tag-Filter anwenden (Kandidaten-Set aus Pre-Filter oder per Lookup)
                if candidate_slugs is not None:
                    if r["slug"] not in candidate_slugs:
                        continue
                elif active_tag_filters:
                    from services.tags import get_page_tags
                    r_tags = await run_blocking(get_page_tags, r.get("wiki", wiki), r["slug"])
                    norm_r_tags = [_norm_tag(t) for t in r_tags]
                    if not all(ft in norm_r_tags for ft in active_tag_filters):
                        continue
                r["title_html"] = _highlight_text(r.get("title", r.get("slug", "")), query)
                r["snippet_html"] = _highlight_text(r.get("snippet", ""), query)
                results.append(r)

        if not results and page_count > 0 and sync_needed_flag:
            sync_hint = True

        raw_mentions_count = 0
        if include_raw and await run_blocking(RAW_DIR.exists):
            def _count_raw_mentions() -> int:
                scanned_bytes = 0
                count = 0
                for f in sorted(RAW_DIR.iterdir())[:100]:
                    if f.is_file() and f.suffix in (".md", ".txt"):
                        try:
                            size = f.stat().st_size
                            if scanned_bytes + size > 2_000_000:
                                break
                            content = f.read_text(encoding="utf-8", errors="replace").lower()
                            scanned_bytes += size
                            if query.lower() in content:
                                count += 1
                        except OSError:
                            continue
                return count
            raw_mentions_count = await run_blocking(_count_raw_mentions)

        target_slug = slugify_german(query)
        if wiki == "all":
            all_slugs = {p["slug"] for pages in page_lists for p in pages}
            slug_exists = target_slug in all_slugs
        else:
            slug_exists = target_slug in {p["slug"] for p in pages_by_wiki.get(wiki, [])}
            
        _u = await run_blocking(get_current_user, request) or {}
        await run_blocking(
            log_action,
            action="search",
            details=f"Suche '{query}' in '{wiki}' – {len(results)} Treffer",
            username=(_u or {}).get("username"),
            user_id=(_u or {}).get("id"),
            request=request,
        )
    else:
        raw_mentions_count = 0
        slug_exists = False

    from services.tags import list_all_tags as _list_tags
    available_tags = await run_blocking(_list_tags, wiki) if wiki != "all" else []
    _tag_filter = tag_filter or ""

    magma_intent = None
    magma_neighbors: list[dict] = []
    magma_weights: dict[str, float] = {}
    if query and results and include_magma:
        try:
            from services.magma_retrieval import adaptive_graph_retrieve
            magma_data = magma_fallback or await run_blocking(
                adaptive_graph_retrieve, query, wiki, 10, 2, results
            )
            magma_intent = magma_data.get("intent")
            magma_neighbors = magma_data.get("neighbors", [])
            magma_weights = magma_data.get("weights", {})
        except Exception:
            pass

    return await run_blocking(render,
        request, "search.html",
        active_page="search", wiki=wiki, wikis=wiki_items,
        query=query, results=results, error=error, sync_hint=sync_hint,
        page_count=page_count,
        raw_mentions_count=raw_mentions_count if query else 0,
        slug_exists=slug_exists if query else False,
        available_tags=available_tags, tag_filter=_tag_filter,
        include_raw=include_raw,
        include_magma=include_magma,
        search_time_ms=search_time_ms, shards_queried=shards_queried,
        magma_intent=magma_intent,
        magma_neighbors=magma_neighbors,
        magma_weights=magma_weights,
    )


@router.get("/lang/{code}")
async def switch_language(code: str, request: Request):
    return await run_blocking(_switch_language_sync, code, request)


def _switch_language_sync(code: str, request: Request):
    from core.config import get_available_languages
    from core.storage import update_user

    available = get_available_languages()
    if code not in available:
        code = "en"
    referrer = request.headers.get("referer") or f"{BASE_PATH}/"
    response = redirect(referrer)
    user = get_current_user(request)
    if user and user.get("id"):
        update_user(user["id"], language=code)
    else:
        response.set_cookie("llmwiki_lang", code, max_age=365 * 24 * 3600)
    return response


@router.get("/docs")
async def docs_page(request: Request):
    return await run_blocking(_docs_page_sync, request)


def _docs_page_sync(request: Request):
    from core.config import resolve_lang
    lang = resolve_lang(
        request.query_params.get("lang"),
        request.cookies.get("llmwiki_lang"),
    )
    template = "docs_de.html" if lang == "de" else "docs.html"
    return render(
        request, template,
        active_page="docs",
        app_version=APP_VERSION,
    )


@router.get("/about")
async def about(request: Request):
    return await run_blocking(_about_sync, request)


def _about_sync(request: Request):
    from core.config import resolve_lang
    lang = resolve_lang(
        request.query_params.get("lang"),
        request.cookies.get("llmwiki_lang"),
    )
    template = "about_de.html" if lang == "de" else "about.html"
    matrix_ver = f"Matrix {APP_VERSION}"
    try:
        from core.config import MATRIX_DATA_ROOT
        if MATRIX_DATA_ROOT.exists():
            shards = list(MATRIX_DATA_ROOT.glob("*_shard_*.db"))
            matrix_ver = f"Matrix {APP_VERSION} · {len(shards)} Shards"
    except Exception:
        pass

    import sys
    from importlib.metadata import version as pkg_version

    def _pv(pkg: str) -> str:
        try:
            return pkg_version(pkg)
        except Exception:
            return "unbekannt"

    try:
        fastapi_ver = _pv("fastapi")
    except Exception:
        fastapi_ver = "unbekannt"

    return render(
        request, template,
        active_page="about",
        app_version=APP_VERSION,
        python_version=sys.version.split()[0],
        fastapi_version=fastapi_ver,
        markdown_version=_pv("markdown"),
        jinja_version=_pv("jinja2"),
        matrix_version=matrix_ver,
        uvicorn_version=_pv("uvicorn"),
    )


@router.get("/admin/status")
async def admin_status(request: Request):
    return await run_blocking(_admin_status_sync, request)


def _admin_status_sync(request: Request):
    from fastapi.responses import JSONResponse

    wiki = request.query_params.get("wiki") or _default_wiki()
    if wiki in ("all", "__all__"):
        wikis = list_wikis(include_stats=False)
        return JSONResponse({
            "sync_needed": any(is_sync_needed(w["slug"]) for w in wikis),
            "pages": sum(len(get_all_wiki_pages(w["slug"])) for w in wikis),
            "server": APP_VERSION,
        })
    return JSONResponse({
        "sync_needed": is_sync_needed(wiki),
        "pages": len(get_all_wiki_pages(wiki)),
        "server": APP_VERSION,
    })


@router.get("/admin/sync")
async def admin_sync(request: Request, admin: dict = Depends(require_admin)):
    from fastapi.responses import JSONResponse

    wiki = request.query_params.get("wiki") or _default_wiki()
    if wiki in ("all", "__all__"):
        all_ok_matrix = True
        all_ok_index = True
        agg_msgs: list[str] = []
        for w in await run_blocking(list_wikis, include_stats=False):
            res = await run_sync_async(w["slug"], force=True)
            all_ok_matrix = all_ok_matrix and res.get("matrix", True)
            all_ok_index = all_ok_index and res.get("index", True)
            agg_msgs.extend(res.get("messages", []))
        results = {"matrix": all_ok_matrix, "index": all_ok_index, "messages": agg_msgs}
    else:
        results = await run_sync_async(wiki, force=True)
    await log_action_async(action="wiki_sync", details=f"Wiki '{wiki}' manuell synchronisiert", user_id=admin["id"], username=admin["username"], request=request)
    fmt = request.query_params.get("format", "html")
    if fmt == "json":
        return JSONResponse({
            "success": results.get("matrix", True) and results.get("index", True),
            "matrix": results.get("matrix", True),
            "index": results.get("index", True),
            "messages": results.get("messages", []),
        })
    status = "[OK] Sync erfolgreich!" if (results.get("matrix", True) and results.get("index", True)) else "[WARN] Sync teilweise fehlgeschlagen"

    # Deduplizieren und Säubern der Log-Nachrichten
    raw_msgs = results.get("messages", [])
    unique_msgs = []
    for msg in raw_msgs:
        if msg and msg not in unique_msgs:
            unique_msgs.append(msg)
    messages = "; ".join(unique_msgs) if unique_msgs else "Matrix-Index aktualisiert"
    return redirect(f"{BASE_PATH}/?sync_status={urlencode(status)}&sync_msg={urlencode(messages)}")



@router.get("/admin/update")
async def admin_update(request: Request):
    return redirect(f"{BASE_PATH}/settings?tab=update")


@router.post("/admin/update/run")
async def admin_update_run(request: Request):
    return redirect(f"{BASE_PATH}/settings?tab=update")


@router.post("/admin/update/check")
async def admin_update_check(request: Request):
    from fastapi.responses import JSONResponse
    admin = await run_blocking(require_admin, request)
    verify_request_csrf(request, admin)
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    raw_token = str(payload.get("github_token", "")).strip() if isinstance(payload, dict) else ""
    github_token = "" if raw_token in ("ghp_xxxxxxxxxxxx", "ghp_...") else raw_token

    # Keep optional credentials in the subprocess environment. Never write
    # them to .git/config or include them in a process argument/URL.
    git_env = None
    if github_token:
        import base64
        git_env = os.environ.copy()
        encoded = base64.b64encode(f"x-access-token:{github_token}".encode("utf-8")).decode("ascii")
        git_env["GIT_CONFIG_COUNT"] = "1"
        git_env["GIT_CONFIG_KEY_0"] = "http.extraHeader"
        git_env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: basic {encoded}"

    version_file = PROJECT_ROOT / "VERSION"

    def _read_local_version() -> str:
        if not version_file.exists():
            return "unbekannt"
        return version_file.read_text(encoding="utf-8").strip()

    local_version = await run_blocking(_read_local_version)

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

    github_version = None
    try:
        # git ls-remote ist read-only – prueft ob Remote-Ref auf neuerem Commit liegt
        ls_proc = await run_blocking(
            subprocess.run,
            ["git", "ls-remote", "origin", "main"],
            capture_output=True, text=True, timeout=15, cwd=str(PROJECT_ROOT), env=git_env,
        )

        if ls_proc.returncode == 0 and ls_proc.stdout.strip():
            remote_hash = ls_proc.stdout.strip().split()[0]
            local_hash_proc = await run_blocking(
                subprocess.run,
                ["git", "rev-parse", "HEAD"],
                capture_output=True, text=True, timeout=5, cwd=str(PROJECT_ROOT),
            )
            local_hash = local_hash_proc.stdout.strip() if local_hash_proc.returncode == 0 else ""

            if remote_hash == local_hash:
                return JSONResponse({
                    "success": True,
                    "local_version": local_version,
                    "github_version": local_version,
                    "update_available": False,
                    "up_to_date": True,
                })

            await run_blocking(
                subprocess.run,
                ["git", "fetch", "origin"],
                capture_output=True, text=True, timeout=30, cwd=str(PROJECT_ROOT), env=git_env,
            )
            show_proc = await run_blocking(
                subprocess.run,
                ["git", "show", "origin/main:VERSION"],
                capture_output=True, text=True, timeout=15, cwd=str(PROJECT_ROOT),
            )
            if show_proc.returncode == 0 and show_proc.stdout.strip():
                github_version = show_proc.stdout.strip()

        # HTTP Fallback, falls git ls-remote scheiterte
        if not github_version:
            import urllib.request
            try:
                raw_url = "https://raw.githubusercontent.com/ZeroDot1/LLMWikiNG/main/VERSION"
                req = urllib.request.Request(raw_url, headers={"User-Agent": "LLMWikiNG-UpdateCheck/2.15"})
                def _fetch_remote_version() -> str | None:
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        return resp.read().decode("utf-8").strip() if resp.status == 200 else None
                github_version = await run_blocking(_fetch_remote_version)
            except Exception:
                pass

    except Exception as e:
        return JSONResponse({"success": False, "error": "Fehler bei der Versionsprüfung."})

    if github_version is None:
        return JSONResponse({"success": False, "error": "Konnte Version von GitHub nicht abrufen."})

    return JSONResponse({
        "success": True,
        "local_version": local_version,
        "github_version": github_version,
        "update_available": github_version != local_version,
        "up_to_date": github_version == local_version,
    })


@router.get("/status")
async def status_dashboard(request: Request):
    return await run_blocking(_status_dashboard_sync, request)


def _status_dashboard_sync(request: Request):
    wiki = request.query_params.get("wiki") or _default_wiki()
    from services.status import get_status_snapshot_for_ui
    snapshot = get_status_snapshot_for_ui(wiki)
    readiness = get_all_wikis_readiness(list_wikis(include_stats=False))

    tools = {}
    for tool in ("jq", "ollama", "agy", "opencode"):
        tools[tool] = shutil.which(tool) is not None
    tools["matrix"] = bool(load_app_config().get("enable_matrix", False))

    config_data = {
        "backend": os.environ.get("LLM_BACKEND", "ollama"),
        "ollama_model": os.environ.get("OLLAMA_MODEL", "llama3.2:3b"),
        "wiki_dir": str(wiki_path(wiki)),
        "raw_dir": str(RAW_DIR),
        "export_dir": str(EXPORT_DIR),
    }

    app_version_text = _read_version()
    update_available = (PROJECT_ROOT / "update.sh").exists()

    return render(
        request, "status.html",
        active_page="status", wiki=wiki, wikis=list_wikis(include_stats=False),
        stats=snapshot["stats"],
        tools=tools,
        config=config_data,
        analytics=snapshot["analytics"],
        mcp_stats=snapshot.get("mcp_stats", {}),
        magma_stats=snapshot.get("magma_stats", {}),
        readiness=readiness,
        sync_needed=snapshot["sync_needed"],
        snapshot_refreshing=snapshot.get("snapshot_refreshing", False),
        snapshot_last_checked=snapshot.get("snapshot_last_checked"),
        snapshot_refresh_error=snapshot.get("snapshot_refresh_error", False),
        app_version=app_version_text,
        update_available=update_available,
    )


@router.get("/status/refresh-status")
async def status_refresh_status(request: Request):
    """Poll the current status worker without computing metrics in the request."""
    from services.status import get_status_refresh_state_for_ui
    wiki = request.query_params.get("wiki") or _default_wiki()
    return await run_blocking(get_status_refresh_state_for_ui, wiki)


@router.get("/lint")
async def lint_dashboard(request: Request):
    wiki = request.query_params.get("wiki") or _default_wiki()
    run_check = request.query_params.get("run", "0") == "1"
    if run_check:
        res = await run_blocking(run_lint, wiki)
    else:
        res = {
            "orphans": [], "missing": [], "stale": [], "missing_raw": [],
            "changed_sources": [], "outdated_citations": [], "missing_type": [], "broken_links": [], "no_tags": [],
            "okf_format_issues": [], "short_pages": [], "link_suggestions": [], "issue_count": 0,
        }
    from services.maintenance_audit import get_latest_maintenance_audit
    maintenance_audit, wikis = await asyncio.gather(
        run_blocking(get_latest_maintenance_audit, wiki),
        run_blocking(list_wikis, include_stats=False),
    )
    return await run_blocking(render,
        request, "lint.html",
        active_page="lint", wiki=wiki, wikis=wikis,
        run_check=run_check,
        maintenance_audit=maintenance_audit,
        orphans=res.get("orphans", []),
        missing=res.get("missing", []),
        stale=res.get("stale", []),
        missing_raw=res.get("missing_raw", []),
        changed_sources=res.get("changed_sources", []),
        outdated_citations=res.get("outdated_citations", []),
        missing_type=res.get("missing_type", []),
        broken_links=res.get("broken_links", []),
        no_tags=res.get("no_tags", []),
        okf_format_issues=res.get("okf_format_issues", []),
        short_pages=res.get("short_pages", []),
        link_suggestions=res.get("link_suggestions", []),
        issue_count=res.get("issue_count", 0),
    )

@router.get("/config")
async def config_get(request: Request):
    return await run_blocking(_config_get_sync, request)


def _config_get_sync(request: Request):
    config_data = load_smtp_config()
    env_user = os.environ.get("GMAIL_USER", "")
    env_pass_exists = bool(os.environ.get("GMAIL_APP_PASSWORD"))
    return render(
        request, "config.html",
        active_page="config",
        config=config_data,
        env_user=env_user,
        env_pass_exists=env_pass_exists,
        success_msg=None,
        error_msg=None,
    )


@router.post("/config")
async def config_post(request: Request):
    form = await request.form()
    smtp_host = form.get("smtp_host", "smtp.gmail.com")
    try:
        smtp_port = int(form.get("smtp_port", "587"))
    except ValueError:
        smtp_port = 587
    smtp_user = (form.get("smtp_user") or "").strip()
    smtp_pass = (form.get("smtp_pass") or "").strip()
    use_tls = form.get("use_tls") == "1"
    recipients = (form.get("recipients") or "").strip()

    new_config = {
        "smtp_host": smtp_host, "smtp_port": smtp_port, "smtp_user": smtp_user,
        "smtp_pass": smtp_pass, "use_tls": use_tls, "recipients": recipients,
    }
    ok = await run_blocking(save_smtp_config, new_config)
    success_msg = "Konfiguration erfolgreich in config.json gespeichert!" if ok else "Fehler beim Speichern der Konfiguration."
    error_msg = None if ok else "Fehler beim Speichern der Konfiguration."

    config_data = await run_blocking(load_smtp_config)
    env_user = os.environ.get("GMAIL_USER", "")
    env_pass_exists = bool(os.environ.get("GMAIL_APP_PASSWORD"))
    return await run_blocking(render,
        request, "config.html",
        active_page="config",
        config=config_data,
        env_user=env_user,
        env_pass_exists=env_pass_exists,
        success_msg=success_msg,
        error_msg=error_msg,
    )


@router.get("/settings")
async def settings_get(request: Request):
    return await run_blocking(_settings_get_sync, request)


def _settings_get_sync(request: Request):
    current_user = get_current_user(request) or {}
    is_admin = current_user.get("role") == "admin"
    app_version_text = _read_version()
    update_available_flag = (PROJECT_ROOT / "update.sh").exists()
    update_log_output = request.query_params.get("update_log") if is_admin else None
    # WICHTIG: update.log wird bewusst NIE geloescht, damit Fehler eines
    # fehlgeschlagenen Updates auch nachtraeglich nachvollziehbar bleiben.
    # reloaded=1 steuert nur noch, ob der Auto-Reload-Countdown laufen darf
    # (Log -> Countdown -> Refresh -> Log -> ... Endlosschleife vermeiden).
    reloaded = request.query_params.get("reloaded") == "1"
    if is_admin and not update_log_output:
        update_log_file = DATA_DIR / "update.log"
        if update_log_file.exists():
            _raw_log = update_log_file.read_text(encoding="utf-8").strip()
            if _raw_log:
                # ANSI-Farbcodes entfernen (falls update.sh das Log selbst geschrieben hat)
                update_log_output = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", _raw_log)

    health_run_check = is_admin and request.query_params.get("run") == "1"
    if health_run_check:
        h = run_lint(_default_wiki())
        health = {
            "orphans": h["orphans"], "missing": h["missing"], "stale": h["stale"],
            "missing_raw": h["missing_raw"], "issue_count": h["issue_count"],
        }
    else:
        health = {"orphans": [], "missing": [], "stale": [], "missing_raw": [], "issue_count": 0}

    # Other roles use settings for personal language/theme preferences only.
    # Do not expose system credentials or admin records in their response.
    smtp_config_data = load_smtp_config() if is_admin else {}
    env_user = os.environ.get("GMAIL_USER", "")
    env_pass_exists = bool(os.environ.get("GMAIL_APP_PASSWORD"))

    from core.config import load_app_config
    from services.backup import list_server_backups
    from services.ai_config import load_ai_config
    cfg = load_app_config() if is_admin else {}
    return render(
        request, "settings.html",
        active_page="settings",
        smtp_config=smtp_config_data,
        env_user=env_user if is_admin else "",
        env_pass_exists=env_pass_exists if is_admin else False,
        audit_config=cfg,
        mcp_config=cfg,
        # Never render configured credentials into the settings HTML. The
        # password field is intentionally blank; the save handler preserves
        # the stored secret when the field is left empty.
        ai_config={**load_ai_config(), "ollama_password": ""} if is_admin else {},
        syntax_highlighting=cfg.get("syntax_highlighting", True),
        all_audit_categories=ALL_CATEGORIES,
        config_success_msg=None,
        config_error_msg=None,
        health_run_check=health_run_check,
        health_orphans=health["orphans"] if is_admin else [],
        health_missing=health["missing"] if is_admin else [],
        health_stale=health["stale"] if is_admin else [],
        health_missing_raw=health["missing_raw"] if is_admin else [],
        health_issue_count=health["issue_count"] if is_admin else 0,
        app_version=app_version_text,
        update_available=update_available_flag if is_admin else False,
        update_log=update_log_output if is_admin else None,
        update_show_countdown=False,
        users=list_users() if is_admin else [],
        keys=list_keys() if is_admin else [],
        new_key=None,
        new_generated_mcp_key=None,
        new_generated_api_key=None,
        syntax_msg=request.query_params.get("syntax_msg"),
        registration_enabled=cfg.get("registration_enabled", True) if is_admin else False,
        server_backups=list_server_backups() if is_admin else [],
        mcp_keys=list_mcp_keys() if is_admin else [],
        mcp_tool_groups=MCP_TOOL_GROUPS,
        lang=current_user.get("language", "de"),
        is_admin=is_admin,
    )


@router.post("/settings/syntax-highlighting/set")
async def settings_syntax_highlighting_set(request: Request):
    """Speichert die globale Option für Syntax-Highlighting in config.json."""
    user = await run_blocking(require_admin, request)
    verify_request_csrf(request, user)
    form = await request.form()
    enabled = form.get("value") == "1" or form.get("enabled") == "1" or form.get("value") == "on"
    from core.config import save_app_config
    ok = await run_blocking(save_app_config, {"syntax_highlighting": bool(enabled)})
    msg = "Syntax-Highlighting aktiviert." if enabled else "Syntax-Highlighting deaktiviert."
    if not ok:
        msg = "Fehler beim Speichern der Einstellung."
    return redirect(f"{BASE_PATH}/settings?syntax_msg={urlencode(msg)}")


@router.get("/settings/ai-config/json")
async def settings_ai_config_json(request: Request):
    return await run_blocking(_settings_ai_config_json_sync, request)


def _settings_ai_config_json_sync(request: Request):
    """Gibt nur nicht-sensitive Statusinformationen zur AI-Konfiguration zurück."""
    require_admin(request)
    from services.ai_config import load_ai_config, in_docker

    cfg = load_ai_config()
    availability = {}
    for key in ("opencode_path", "hermes_path", "agy_path"):
        path = cfg.get(key, "")
        availability[key] = bool(path) and Path(path).is_file()
    return JSONResponse({"docker": in_docker(), "availability": availability})


@router.post("/settings/ai-config")
async def settings_ai_config_post(request: Request):
    """Speichert die AI-Integrations-Konfiguration in ai.config.json."""
    admin = await run_blocking(require_admin, request)
    form = await request.form()
    verify_request_csrf(request, admin, str(form.get("csrf_token") or ""))
    from services.ai_config import save_ai_config

    def _int(name: str, fallback: int) -> int:
        raw = (form.get(name) or "").strip()
        try:
            return int(raw)
        except TypeError, ValueError:
            return fallback

    updates = {
        "ollama_host": (form.get("ollama_host") or "127.0.0.1").strip(),
        "ollama_port": _int("ollama_port", 11434),
        "ollama_username": (form.get("ollama_username") or "").strip(),
        "ollama_model": (form.get("ollama_model") or "").strip(),
        "opencode_path": (form.get("opencode_path") or "").strip(),
        "hermes_path": (form.get("hermes_path") or "").strip(),
        "agy_path": (form.get("agy_path") or "").strip(),
    }
    # A blank password field means “keep the current secret”. This lets the
    # UI avoid sending or rendering the stored credential on every save.
    submitted_password = (form.get("ollama_password") or "").strip()
    if submitted_password:
        updates["ollama_password"] = submitted_password
    ok = await run_blocking(save_ai_config, updates)
    msg = "AI-Integration gespeichert." if ok else "Fehler beim Speichern der AI-Integration."
    return redirect(f"{BASE_PATH}/settings?tab=ai&ai_msg={urlencode(msg)}")


def _trigger_server_restart() -> None:
    """Leitet einen sauberen Server-Neustart ein.

    Der aktuelle uvicorn-Worker wird nach einer kurzen Verzögerung mit
    ``SIGTERM`` beendet, sodass der Browser die Response noch empfangen kann.
    Im Docker-Container (``restart: always``) oder via Systemd/start.sh wird
    der Prozess dadurch automatisch mit dem NEUEN Code neu hochgefahren –
    das verhindert, dass nach einem Update weiterhin der alte (fehlerhafte)
    Code im Speicher läuft.
    """
    import os
    import signal
    import time
    import threading

    pid_file = PROJECT_ROOT / "llmwiking.pid"

    def _kill():
        time.sleep(1)  # Browser Zeit geben, die Response zu empfangen
        try:
            if pid_file.exists():
                try:
                    pid = int(pid_file.read_text(encoding="utf-8").strip())
                    if pid and pid != os.getpid() and os.kill(pid, 0):
                        os.kill(pid, signal.SIGTERM)
                        return
                except ValueError, ProcessLookupError, PermissionError:
                    pass
        except Exception:
            pass
        # Fallback: eigenen Prozess beenden
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=_kill, daemon=True).start()


def _is_containerized_runtime() -> bool:
    """Use the updater's container detection to avoid scheduling a second stop."""
    if Path("/.dockerenv").is_file() or Path("/run/.containerenv").is_file():
        return True
    try:
        return bool(re.search(r"/(?:docker|lxc|containerd)/", Path("/proc/1/cgroup").read_text(encoding="utf-8")))
    except OSError:
        return False


def _schedule_update_restart() -> None:
    """Let the container supervisor restart containers; signal standalone hosts."""
    if not _is_containerized_runtime():
        _trigger_server_restart()


@router.post("/settings")
async def settings_post(request: Request):
    admin = await run_blocking(require_admin, request)
    form = await request.form()
    verify_request_csrf(request, admin, str(form.get("csrf_token") or ""))
    action = form.get("action", "")

    app_version_text = await run_blocking(_read_version)
    update_available_flag = await run_blocking((PROJECT_ROOT / "update.sh").exists)
    update_log_output = None
    config_success_msg = None
    config_error_msg = None
    new_generated_mcp_key = None
    new_generated_api_key = None
    update_restart_ok = False

    if action == "run_update":
        update_script = PROJECT_ROOT / "update.sh"
        github_token = (form.get("github_token") or "").strip()

        env = os.environ.copy()
        if github_token:
            env["GITHUB_TOKEN"] = github_token

        log_file = DATA_DIR / "update.log"
        await run_blocking(DATA_DIR.mkdir, parents=True, exist_ok=True)
        # Vorheriges Log als Historie erhalten (update.log wird nie geloescht).
        from core.config import rotate_update_log
        await run_blocking(rotate_update_log, log_file, DATA_DIR)
        if not await run_blocking(update_script.exists):
            update_log_output = "FEHLER: update.sh nicht gefunden."
            await run_blocking(log_file.write_text, update_log_output + "\n", encoding="utf-8")
        else:
            try:
                await run_blocking(log_file.write_text, "", encoding="utf-8")

                # ACHTUNG: async-Route -> blockierenden Subprozess via to_thread
                # auslagern, sonst friert die Event-Loop (Hänger) ein.
                proc = await run_blocking(
                    subprocess.run,
                    [str(update_script)],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    cwd=str(PROJECT_ROOT),
                    env=env,
                )
                # ANSI-Farbcodes aus Output entfernen (fuer saubere HTML-Anzeige)
                raw_output = proc.stdout + proc.stderr
                update_log_output = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", raw_output)

                # Neustart NUR wenn update.sh erfolgreich war (Exit-Code 0).
                # Bei Fehlern (z. B. fehlende Python-Pakete) hat update.sh selbst
                # keinen Neustart ausgeloest; der alte Server bleibt erreichbar.
                if proc.returncode == 0:
                    update_restart_ok = True
                    # update.sh already schedules PID 1 termination in a
                    # container. A second signal here races the container
                    # supervisor and can cut off the update response.
                    await run_blocking(_schedule_update_restart)
                else:
                    update_log_output += (
                        "\n\n[FEHLER] Update fehlgeschlagen – der Server wurde NICHT neu gestartet. "
                        "Bitte Log pruefen und fehlende Python-Abhaengigkeiten nachinstallieren: "
                        "pip install -r requirements.txt"
                    )

                await run_blocking(log_file.write_text, update_log_output, encoding="utf-8")
            except subprocess.TimeoutExpired:
                update_log_output = "FEHLER: Update-Skript hat 300 Sekunden ueberschritten."
                await run_blocking(log_file.write_text, update_log_output + "\n", encoding="utf-8")
            except Exception as e:
                update_log_output = f"FEHLER: {e}"
                await run_blocking(log_file.write_text, update_log_output + "\n", encoding="utf-8")
    elif action == "restart_server":
        # Startet den Server neu, indem der Hauptprozess beendet wird.
        # Im Docker-Container (restart: always) oder via Systemd wird der Prozess sofort neu gestartet.
        _trigger_server_restart()
        config_success_msg = "Server-Neustart wurde initiiert. Bitte lade die Seite in 5 Sekunden neu."
    elif action == "save_audit_config":
        from core.config import save_app_config
        audit_enabled = form.get("audit_enabled") == "1"
        enabled_cats = [c.strip() for c in form.getlist("audit_categories") if c.strip()]
        disabled = [c for c in ALL_CATEGORIES if c not in enabled_cats]
        await run_blocking(save_app_config, {"audit_enabled": audit_enabled, "audit_disabled_categories": disabled})
        
        user = admin
        await log_action_async(action="settings_change", details=f"Audit-Konfiguration gespeichert: enabled={audit_enabled}, disabled={disabled}", username=user.get("username"), user_id=user.get("id"), request=request)
        config_success_msg = "Audit-Konfiguration gespeichert!"
    elif action == "generate_mcp_keys":
        from core.config import save_app_config
        from core.storage import create_key, create_mcp_key
        
        user = admin
        user_id = user.get("id")
        if not user_id:
            admins = [u for u in await run_blocking(list_users) if u.get("role") == "admin"]
            user_id = admins[0]["id"] if admins else "admin"
        
        # Per-User MCP-Key mit vollem Tool-Zugriff erstellen
        all_tool_names = []
        for group in MCP_TOOL_GROUPS.values():
            all_tool_names.extend(group.get("tools", []))
        all_tool_names = sorted(set(all_tool_names))
        
        mcp_key_obj, raw_mcp_key = await run_blocking(create_mcp_key,
            user_id=user_id,
            name="MCP-Agent-Key-Auto",
            allowed_tools=[],  # Leer = alle Tools erlaubt
        )
        
        key_obj, raw_api_key = await run_blocking(create_key,
            user_id=user_id,
            name="MCP-Agent-API-Key",
            require_password=False,
            scopes=["read", "write"]
        )
        
        # MCP-Server aktivieren (Legacy-Key bleibt gesetzt für Rückwärtskompatibilität)
        await run_blocking(save_app_config, {
            "enable_mcp_server": True,
        })
        
        await log_action_async(
            action="settings_change",
            details=f"Sicherer Per-User MCP-Key und passender API-Key generiert (User: {user.get('username', 'unknown')})",
            username=user.get("username"),
            user_id=user.get("id"),
            request=request,
        )
        config_success_msg = "Sicherer MCP-Key und passender API-Key wurden erfolgreich generiert! Den MCP-Key jetzt kopieren — er ist danach nicht mehr lesbar."
        new_generated_mcp_key = raw_mcp_key
        new_generated_api_key = raw_api_key
    elif action == "save_mcp_config":
        from core.config import save_app_config
        enable_mcp_server = form.get("enable_mcp_server") == "1"
        llmwiking_mcp_key = (form.get("llmwiking_mcp_key") or "").strip()
        await run_blocking(save_app_config, {
            "enable_mcp_server": enable_mcp_server,
            "llmwiking_mcp_key": llmwiking_mcp_key,
        })
        
        user = admin
        await log_action_async(
            action="settings_change",
            details=f"MCP-Konfiguration gespeichert: enabled={enable_mcp_server}",
            username=user.get("username"),
            user_id=user.get("id"),
            request=request,
        )
        config_success_msg = "MCP-Konfiguration erfolgreich gespeichert!"
    elif action == "save_registration":
        from core.config import save_app_config
        registration_enabled = form.get("registration_enabled") == "1"
        await run_blocking(save_app_config, {"registration_enabled": registration_enabled})
        user = admin
        await log_action_async(
            action="settings_change",
            details=f"Registrierung {'aktiviert' if registration_enabled else 'deaktiviert'}",
            username=user.get("username"),
            user_id=user.get("id"),
            request=request,
        )
        config_success_msg = "Registrierung wurde {}.".format("aktiviert" if registration_enabled else "deaktiviert")
    elif action == "save_search_limits":
        from core.config import save_app_config
        def _bound_int(name: str, default: int, lo: int, hi: int) -> int:
            try:
                return max(lo, min(hi, int((form.get(name) or "").strip())))
            except ValueError:
                return default
        updates = {
            "search_result_limit": _bound_int("search_result_limit", 60, 5, 500),
            "search_display_limit": _bound_int("search_display_limit", 40, 5, 200),
            "matrix_search_limit": _bound_int("matrix_search_limit", 60, 5, 500),
            "context_pack_max_tokens": _bound_int("context_pack_max_tokens", 8000, 500, 12000),
            "context_pack_limit": _bound_int("context_pack_limit", 16, 1, 16),
            "ram_cache_ttl_seconds": _bound_int("ram_cache_ttl_minutes", 300, 0, 1440) * 60,
        }
        await run_blocking(save_app_config, updates)
        if updates["ram_cache_ttl_seconds"] == 0:
            from services.matrix_searcher import clear_ram_caches
            await run_blocking(clear_ram_caches)
        user = admin
        await log_action_async(
            action="settings_change",
            details=f"Such- & Ergebnis-Limits gespeichert: {updates}",
            username=user.get("username"),
            user_id=user.get("id"),
            request=request,
        )
        from core.config import Translator
        config_success_msg = await run_blocking(
            lambda: Translator(admin.get("language", "de"))("settings.matrix_search_saved")
        )
    elif action == "flush_ram_caches":
        from core.config import Translator
        from services.matrix_searcher import clear_ram_caches
        release_stats = await run_blocking(clear_ram_caches)
        user = admin
        await log_action_async(
            action="settings_change",
            details=(
                "Matrix-RAM-Caches geleert: "
                f"{release_stats['entries_removed']} Einträge, "
                f"ca. {release_stats['estimated_bytes_freed']} Bytes freigegeben"
            ),
            username=user.get("username"),
            user_id=user.get("id"),
            request=request,
        )
        config_success_msg = await run_blocking(
            lambda: Translator(user.get("language", "de"))(
                "settings.ram_cache_flush_success",
                entries=release_stats["entries_removed"],
                bytes=release_stats["estimated_bytes_freed"],
            )
        )
    else:
        smtp_host = form.get("smtp_host", "smtp.gmail.com")
        try:
            smtp_port = int(form.get("smtp_port", "587"))
        except ValueError:
            smtp_port = 587
        smtp_user = (form.get("smtp_user") or "").strip()
        smtp_pass = (form.get("smtp_pass") or "").strip()
        use_tls = form.get("use_tls") == "1"
        recipients = (form.get("recipients") or "").strip()
        new_config = {
            "smtp_host": smtp_host, "smtp_port": smtp_port, "smtp_user": smtp_user,
            "smtp_pass": smtp_pass, "use_tls": use_tls, "recipients": recipients,
        }
        if await run_blocking(save_smtp_config, new_config):
            config_success_msg = "Konfiguration erfolgreich in config.json gespeichert!"
        else:
            config_error_msg = "Fehler beim Speichern der Konfiguration."

    return await run_blocking(
        _settings_post_render_sync, request, config_success_msg, config_error_msg,
        app_version_text, update_available_flag, update_log_output, update_restart_ok,
        new_generated_mcp_key, new_generated_api_key,
    )


def _settings_post_render_sync(
    request, config_success_msg, config_error_msg, app_version_text,
    update_available_flag, update_log_output, update_restart_ok,
    new_generated_mcp_key, new_generated_api_key,
):
    health_run_check = request.query_params.get("run") == "1"
    if health_run_check:
        h = run_lint(_default_wiki())
        health = {
            "orphans": h["orphans"], "missing": h["missing"], "stale": h["stale"],
            "missing_raw": h["missing_raw"], "issue_count": h["issue_count"],
        }
    else:
        health = {"orphans": [], "missing": [], "stale": [], "missing_raw": [], "issue_count": 0}

    smtp_config_data = load_smtp_config()
    env_user = os.environ.get("GMAIL_USER", "")
    env_pass_exists = bool(os.environ.get("GMAIL_APP_PASSWORD"))

    from core.config import load_app_config
    from services.ai_config import load_ai_config
    cfg_post = load_app_config()
    return render(
        request, "settings.html",
        active_page="settings",
        is_admin=True,
        smtp_config=smtp_config_data,
        env_user=env_user,
        env_pass_exists=env_pass_exists,
        audit_config=cfg_post,
        mcp_config=cfg_post,
        ai_config={**load_ai_config(), "ollama_password": ""},
        syntax_highlighting=cfg_post.get("syntax_highlighting", True),
        all_audit_categories=ALL_CATEGORIES,
        config_success_msg=config_success_msg,
        config_error_msg=config_error_msg,
        health_run_check=health_run_check,
        health_orphans=health["orphans"],
        health_missing=health["missing"],
        health_stale=health["stale"],
        health_missing_raw=health["missing_raw"],
        health_issue_count=health["issue_count"],
        app_version=app_version_text,
        update_available=update_available_flag,
        update_log=update_log_output,
        update_show_countdown=update_restart_ok,
        users=list_users(),
        keys=list_keys(),
        new_key=None,
        new_generated_mcp_key=new_generated_mcp_key,
        new_generated_api_key=new_generated_api_key,
        registration_enabled=cfg_post.get("registration_enabled", True),
        mcp_keys=list_mcp_keys(),
        mcp_tool_groups=MCP_TOOL_GROUPS,
        lang=get_current_user(request).get("language", "de"),
    )
@router.get("/briefings")
async def briefings_get(request: Request):
    return await run_blocking(_briefings, request, form=None)


@router.post("/briefings")
async def briefings_post(request: Request):
    form = await request.form()
    return await run_blocking(_briefings, request, form=form)


def _briefings(request: Request, form):
    wiki = request.query_params.get("wiki") or _default_wiki()
    week_arg = request.query_params.get("week") or (form and form.get("week"))
    today = date.today()
    if not week_arg:
        iso = today.isocalendar()
        week_arg = f"{iso[0]}-W{iso[1]:02d}"

    try:
        year, week_num = _parse_week_string(week_arg)
    except Exception:
        iso = today.isocalendar()
        week_arg = f"{iso[0]}-W{iso[1]:02d}"
        year, week_num = iso[0], iso[1]

    start_date = date.fromisocalendar(year, week_num, 1)
    end_date = date.fromisocalendar(year, week_num, 7)

    pages = get_all_wiki_pages(wiki)
    week_pages = []

    for p in pages:
        if p["slug"] in ("index", "log", "ingestlater") or p["slug"].startswith("briefing-"):
            continue
        file_path = wiki_path(wiki) / f"{p['slug']}.md"
        if file_path.exists():
            try:
                stat = file_path.stat()
                mtime_date = datetime.fromtimestamp(stat.st_mtime, tz=UTC).date()
                created_date = None
                content = file_path.read_text(encoding="utf-8", errors="replace")
                fm_match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
                if fm_match:
                    for line in fm_match.group(1).split("\n"):
                        if line.startswith("timestamp:"):
                            created_str = line.split(":", 1)[1].strip().strip('"\'')
                            try:
                                created_date = date.fromisoformat(created_str[:10])
                            except ValueError:
                                pass
                in_week = False
                if created_date and start_date <= created_date <= end_date:
                    in_week = True
                elif start_date <= mtime_date <= end_date:
                    in_week = True
                if in_week:
                    week_pages.append(p)
            except Exception:
                pass

    success_msg = None
    error_msg = None
    email_simulation = None
    smtp_cfg = load_smtp_config()

    if form is not None:
        action = form.get("action")
        if action == "generate":
            briefing_slug = f"briefing-{year}-w{week_num:02d}"
            briefing_path = wiki_path(wiki) / f"{briefing_slug}.md"
            list_items = [f"- **[{wp['title']}]({BASE_PATH}/wiki/{wiki}/{wp['slug']})** — {wp['desc']}" for wp in week_pages]
            list_text = "\n".join(list_items) if list_items else "- Keine neuen Einträge in dieser Woche."
            template = (
                f"---\n"
                f"type: timeline\n"
                f'title: "Wochenbericht: {year}-W{week_num:02d}"\n'
                f"description: \"Wochenbericht für die Kalenderwoche {week_num:02d} im Jahr {year}\"\n"
                f"timestamp: {today.isoformat()}T00:00:00Z\n"
                f"---\n\n"
                f"# [NEWS] Wochenbericht: {year}-W{week_num:02d}\n\n"
                f"Zusammenfassung des Wissenszuwachses vom {start_date.strftime('%d.%m.%Y')} bis zum {end_date.strftime('%d.%m.%Y')}.\n\n"
                f"## 🆕 Neue & geänderte Themen\n\n"
                f"{list_text}\n\n"
                f"##  Ausblick & Synthese\n"
                f"Automatisch generiertes Briefing für den Wissensspeicher.\n"
            )
            briefing_path.write_text(template, encoding="utf-8")
            request_sync_background(wiki)
            return redirect(f"{BASE_PATH}/wiki/{wiki}/{urlencode(briefing_slug)}?success_msg={urlencode('Wochenbericht erfolgreich generiert!')}")

        elif action == "email":
            to_emails = (form.get("to_emails") or "").strip()
            recipients = [e.strip() for e in to_emails.split(",") if e.strip()]
            subject = f"[NEWS] LLMWikiNG Wochenbericht {year}-W{week_num:02d}"
            email_html = (
                f"<div style='font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, \"Segoe UI\", \"Cantarell\", \"Noto Sans\", Roboto, sans-serif; max-width: 600px; margin: auto; padding: 1.5rem; border: 1px solid #ddd; border-radius: 8px; background: #fafafa; color: black;'>"
                f"<h2 style='color: #4f46e5; border-bottom: 2px solid #4f46e5; padding-bottom: 0.5rem;'>[NEWS] LLMWikiNG Wochenbericht {year}-W{week_num:02d}</h2>"
                f"<p style='color: #555;'>Hallo,</p>"
                f"<p style='color: #555;'>hier ist deine wöchentliche Übersicht über die neuen Themen im Recht-Wiki (Zeitraum: {start_date.strftime('%d.%m.%Y')} bis {end_date.strftime('%d.%m.%Y')}):</p>"
                f"<ul style='padding-left: 1.2rem;'>"
            )
            for wp in week_pages:
                email_html += f"<li style='margin-bottom: 0.8rem;'><strong>{wp['title']}</strong> — {wp['desc']}</li>"
            if not week_pages:
                email_html += "<li style='color: #888;'>Keine neuen Einträge in dieser Woche.</li>"
            try:
                from services.lint import get_wiki_connectivity
                conn = get_wiki_connectivity(wiki)
                conn_line = (
                    f"Graph-Konnektivität: Giant Component {conn['giant_component_pct']}% "
                    f"({conn['giant_component_size']} Seiten), {conn['components_count']} Komponenten, "
                    f"Waisenquote {conn['orphan_pct']}%"
                )
            except Exception:
                conn_line = ""
            email_html += (
                f"</ul>"
                + (f"<p style='font-size: 0.85rem; color: #444; background: #f3f4f6; padding: 0.6rem 0.8rem; border-radius: 6px;'>{conn_line}</p>" if conn_line else "")
                + f"<hr style='border: none; border-top: 1px solid #eee; margin: 1.5rem 0;'>"
                f"<p style='font-size: 0.8rem; color: #888; text-align: center;'>Generiert von LLMWikiNG · Unlicense</p>"
                f"</div>"
            )
            try:
                sent_to = send_real_email(subject, email_html, to_list_override=recipients)
                success_msg = f"E-Mail erfolgreich an {', '.join(sent_to)} versendet!"
            except Exception as e:
                error_msg = f"Fehler beim E-Mail-Versand: {e}"
            email_simulation = {
                "to": ", ".join(recipients) if recipients else smtp_cfg.get("recipients", ""),
                "subject": subject,
                "html": email_html,
            }

    default_smtp_user = smtp_cfg.get("smtp_user") or os.environ.get("GMAIL_USER", "")
    has_env_creds = bool(os.environ.get("GMAIL_USER") and os.environ.get("GMAIL_APP_PASSWORD")) or bool(smtp_cfg.get("smtp_user") and smtp_cfg.get("smtp_pass"))
    recipients_value = smtp_cfg.get("recipients", "")

    return render(
        request, "briefing.html",
        active_page="briefings", wiki=wiki, wikis=list_wikis(include_stats=False),
        week=week_arg,
        start_date=start_date,
        end_date=end_date,
        week_pages=week_pages,
        success_msg=success_msg,
        error_msg=error_msg,
        email_simulation=email_simulation,
        default_smtp_user=default_smtp_user,
        has_env_creds=has_env_creds,
        recipients_value=recipients_value,
        smtp_cfg=smtp_cfg,
    )


@router.get("/edit")
async def edit_get(request: Request):
    return await run_blocking(_edit_get_sync, request)


def _edit_get_sync(request: Request):
    wiki = request.query_params.get("wiki") or _default_wiki()
    filename = request.query_params.get("filename", "")
    folder = request.query_params.get("folder", "wiki")
    editor_filename = filename if not filename or filename.endswith(".md") else f"{filename}.md"
    editor_is_system_page = (
        folder == "wiki"
        and Path(editor_filename.replace("\\", "/")).name.casefold() in {"index.md", "log.md", "ingestlater.md"}
    )
    content = ""

    target_dir = _wiki_root_or_404(wiki) if folder == "wiki" else RAW_DIR
    error_msg = request.query_params.get("error_msg")

    if filename:
        clean_filename = filename
        if not clean_filename.endswith(".md"):
            clean_filename += ".md"
        filepath = (target_dir / clean_filename).resolve()
        if not filepath.is_relative_to(target_dir.resolve()):
            raise HTTPException(status_code=400, detail="Path traversal blocked")
        if filepath.exists() and filepath.is_file():
            try:
                content = filepath.read_text(encoding="utf-8", errors="replace")
                filename = clean_filename
            except Exception:
                pass

    import sys
    from importlib.metadata import version as _pkg_version

    def _pv(pkg):
        try:
            return _pkg_version(pkg)
        except Exception:
            return "unbekannt"

    return render(
        request, "editor.html",
        active_page="editor", wiki=wiki, wikis=list_wikis(include_stats=False),
        filename=filename,
        content=content,
        sources_text=editor_source_lines(content),
        sources_json=json.dumps(
            read_source_metadata(content)[1], ensure_ascii=False, indent=2, default=str,
        ),
        editor_is_system_page=editor_is_system_page,
        folder=folder,
        editor_folder=folder,
        editor_wiki=wiki,
        app_version=APP_VERSION,
        python_version=sys.version.split()[0],
        markdown_version=_pv("markdown"),
        matrix_version=f"Matrix {APP_VERSION}",
        jinja_version=_pv("jinja2"),
        error_msg=error_msg,
    )


@router.post("/edit/preview")
async def edit_preview(request: Request):
    form = await request.form()
    text = str(form.get("content") or "")
    return HTMLResponse(await run_blocking(render_markdown_preview, text))


@router.post("/edit/save")
async def edit_save(request: Request):
    user = await run_blocking(require_login, request)
    is_json = request.headers.get("content-type", "").startswith("application/json")
    if is_json:
        payload = await request.json()
    else:
        form = await request.form()
        payload = dict(form)

    filename = str(payload.get("filename") or "").strip()
    content = str(payload.get("content") or "")
    # Heading permalink anchors are renderer output, not authored Markdown.
    content = re.sub(r"\[¶\]\(#[^)]+\)", "", content)
    folder = str(payload.get("folder") or "wiki")
    wiki = str(request.query_params.get("wiki") or payload.get("wiki") or _default_wiki())
    force = bool(payload.get("force"))
    client_hash = payload.get("client_hash")

    if not filename:
        if is_json:
            return JSONResponse(status_code=400, content={"detail": "Dateiname erforderlich"})
        return redirect(f"{BASE_PATH}/edit?folder={urlencode(folder)}&error_msg={urlencode('Dateiname erforderlich')}")

    if not filename.endswith(".md"):
        filename += ".md"

    normalized_filename = filename.replace("\\", "/")
    reserved_name = Path(normalized_filename).name.casefold() if folder == "wiki" else ""
    is_reserved_index = reserved_name == "index.md"
    is_bundle_root_index = is_reserved_index and str(Path(normalized_filename).parent) == "."
    is_reserved_log = reserved_name == "log.md"
    is_ingestlater = reserved_name == "ingestlater.md"

    if ".." in filename.split("/") or ".." in filename.split("\\"):
        if is_json:
            return JSONResponse(status_code=400, content={"detail": "Path-Traversal blockiert"})
        return redirect(f"{BASE_PATH}/edit?folder={urlencode(folder)}&error_msg={urlencode('Path-Traversal blockiert')}")

    target_dir = await run_blocking(_wiki_root_or_404, wiki) if folder == "wiki" else RAW_DIR
    await run_blocking(target_dir.mkdir, parents=True, exist_ok=True)

    def _resolve_editor_target() -> tuple[Path, bool]:
        root = target_dir.resolve()
        path = (target_dir / filename).resolve()
        return path, path.is_relative_to(root)

    filepath, target_is_contained = await run_blocking(_resolve_editor_target)
    if not target_is_contained:
        if is_json:
            return JSONResponse(status_code=400, content={"detail": "Path-Traversal blockiert"})
        return redirect(f"{BASE_PATH}/edit?folder={urlencode(folder)}&error_msg={urlencode('Path-Traversal blockiert')}")

    try:
        if folder == "wiki":
            page_title = filename[:-3]
            if is_reserved_index:
                from services.okf import validate_index
                index_errors = validate_index(content, is_bundle_root=is_bundle_root_index)
                if index_errors:
                    detail = "; ".join(index_errors)
                    if is_json:
                        return JSONResponse(status_code=400, content={"detail": detail})
                    return redirect(
                        f"{BASE_PATH}/edit?wiki={urlencode(wiki)}&filename={urlencode(filename)}"
                        f"&folder={urlencode(folder)}&error_msg={urlencode(detail)}"
                    )
            elif is_reserved_log:
                from services.okf import validate_log
                log_errors = validate_log(content)
                if log_errors:
                    detail = "; ".join(log_errors)
                    if is_json:
                        return JSONResponse(status_code=400, content={"detail": detail})
                    return redirect(
                        f"{BASE_PATH}/edit?wiki={urlencode(wiki)}&filename={urlencode(filename)}"
                        f"&folder={urlencode(folder)}&error_msg={urlencode(detail)}"
                    )
            elif not is_ingestlater:
                content = ensure_okf_frontmatter(content, title=page_title)
                supplied_sources = payload.get("sources")
                if supplied_sources is None:
                    supplied_sources = payload.get("sources_text")
                try:
                    content = ensure_source_attribution(content, supplied_sources)
                except ValueError as exc:
                    if is_json:
                        return JSONResponse(status_code=400, content={"detail": str(exc)})
                    return redirect(
                        f"{BASE_PATH}/edit?wiki={urlencode(wiki)}&filename={urlencode(filename)}"
                        f"&folder={urlencode(folder)}&error_msg={urlencode(str(exc))}"
                    )
            filepath_exists = await run_blocking(filepath.exists)
            if not filepath_exists and not force and not is_reserved_index:
                from services.quality import find_similar_pages
                similar = await run_blocking(find_similar_pages, wiki, page_title, content, exclude_slug=page_title)
                if similar:
                    detail = "Ähnliche Seiten existieren bereits. Prüfe die Treffer oder speichere bewusst mit force=true."
                    if is_json:
                        return JSONResponse(status_code=409, content={"detail": detail, "duplicates": similar})
                    return redirect(
                        f"{BASE_PATH}/edit?wiki={urlencode(wiki)}&filename={urlencode(filename)}"
                        f"&folder={urlencode(folder)}&error_msg={urlencode(detail)}"
                    )

        # Conflict detection and replacement are one per-file transaction so
        # simultaneous WebUI/API writes cannot both pass against stale data.
        from services.editor import save_editor_page
        action_type, conflict = await run_blocking(
            save_editor_page,
            filepath,
            wiki,
            filename[:-3],
            content,
            client_loaded_hash=client_hash,
            force=force,
            is_wiki=folder == "wiki",
        )
        if conflict:
            error_detail = "Konflikt erkannt: Die Seite wurde seit dem letzten Laden geändert. Bitte lade sie neu."
            if is_json:
                return JSONResponse(status_code=409, content={"detail": error_detail, "conflict": conflict})
            return redirect(
                f"{BASE_PATH}/edit?wiki={urlencode(wiki)}&filename={urlencode(filename)}"
                f"&folder={urlencode(folder)}&error_msg={urlencode(error_detail)}"
            )
        try:
            await run_blocking(append_okf_log, action_type, filename, f"Datei im Browser-Editor bearbeitet ({folder})", wiki)
            request_sync_background(wiki)
            await log_action_async(action="page_save", details=f"Datei '{filename}' in '{folder}' (Wiki: {wiki}) als {action_type} gespeichert", user_id=user["id"], username=user["username"], request=request)
        except Exception:
            pass

        success_msg = f"Datei '{filename}' erfolgreich in {folder}/ gespeichert."
        if folder == "wiki":
            page_slug = filename[:-3]
            redirect_url = f"{BASE_PATH}/wiki/{wiki}/{urlencode(page_slug)}?success_msg={urlencode(success_msg)}"
        else:
            redirect_url = f"{BASE_PATH}/edit?wiki={urlencode(wiki)}&folder={urlencode(folder)}&success_msg={urlencode(success_msg)}"

        if is_json:
            return JSONResponse(content={"ok": True, "redirect": redirect_url, "message": success_msg})
        return redirect(redirect_url)
    except Exception as e:
        if is_json:
            return JSONResponse(status_code=500, content={"detail": f"Fehler beim Speichern: {e}"})
        err_msg = urlencode(f"Fehler beim Speichern: {e}")
        return redirect(f"{BASE_PATH}/edit?wiki={urlencode(wiki)}&filename={urlencode(filename)}&folder={urlencode(folder)}&error_msg={err_msg}")


@router.get("/admin/clear-log")
async def clear_log(request: Request, admin: dict = Depends(require_admin)):
    return await run_blocking(_clear_log_sync, request, admin)


def _clear_log_sync(request: Request, admin: dict):
    wiki = request.query_params.get("wiki") or "main"
    log_path = wiki_path(wiki) / "log.md"
    today = date.today().isoformat()
    try:
        from core.file_locks import lock_path
        from core.config import _atomic_write
        template = (
            f"# Wiki-Aktivitätslogbuch\n\n"
            f"## {today}\n"
            f"- **Clear**: Logbuch zurückgesetzt\n"
        )
        with lock_path(log_path):
            _atomic_write(log_path, template)
        request_sync_background(wiki)
        log_action(action="activity_log_clear", details=f"Aktivitätslogbuch für Wiki '{wiki}' geleert", user_id=admin["id"], username=admin["username"], request=request)
        return redirect(f"{BASE_PATH}/audit?success_msg={urlencode('Logbuch zurückgesetzt. Alle Aktivitäten werden im Audit-Log erfasst.')}")
    except Exception as e:
        return redirect(f"{BASE_PATH}/audit?error_msg={urlencode(f'Fehler beim Leeren des Logbuchs: {e}')}")


from fastapi.responses import FileResponse
from fastapi import UploadFile, File

@router.get("/settings/backup")
async def settings_backup(request: Request, admin: dict = Depends(require_admin)):
    return await run_blocking(_settings_backup_sync, request)


def _settings_backup_sync(request: Request):
    from services.backup import create_backup_xz
    from datetime import datetime
    
    backup_filename = f"llmwiki_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.tar.xz"
    backup_path = PROJECT_ROOT / "data" / backup_filename
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    create_backup_xz(backup_path)
    return FileResponse(path=backup_path, filename=backup_filename, media_type="application/x-xz")

@router.post("/settings/restore")
async def settings_restore(
    request: Request,
    backup_file: UploadFile = File(...),
    csrf_token: str = Form(""),
    admin: dict = Depends(require_admin),
):
    from services.backup import restore_backup_xz
    from core.storage import list_users, save_users
    from api.deps import get_current_user
    from services.audit import log_action
    
    verify_request_csrf(request, admin, csrf_token)
    current_user = admin
    current_uid = current_user.get("id") if current_user else None
    current_username = current_user.get("username") if current_user else None
    current_hash = current_user.get("password_hash") if current_user else None
    current_role = current_user.get("role", "admin") if current_user else "admin"

    temp_archive = PROJECT_ROOT / "data" / "temp_restore.tar.xz"
    await run_blocking(temp_archive.parent.mkdir, parents=True, exist_ok=True)
    
    archive_content = await backup_file.read()
    await run_blocking(temp_archive.write_bytes, archive_content)
        
    try:
        await run_blocking(restore_backup_xz, temp_archive)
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
            
        if await run_blocking(temp_archive.exists):
            await run_blocking(temp_archive.unlink)
            
        await log_action_async(action="backup_restore", details="Backup aus Upload-Datei wiederhergestellt", username=current_username, user_id=current_uid, request=request)
        from services.sync import request_sync_background
        request_sync_background("main")
            
        return redirect(f"{BASE_PATH}/settings?tab=backup&config_success_msg={urlencode('Backup erfolgreich wiederhergestellt!')}")
    except Exception as e:
        if await run_blocking(temp_archive.exists):
            await run_blocking(temp_archive.unlink)
        return redirect(f"{BASE_PATH}/settings?tab=backup&config_error_msg={urlencode(f'Restore fehlgeschlagen: {e}')}")

@router.post("/settings/backup/create")
async def settings_backup_create(
    request: Request, csrf_token: str = Form(""), admin: dict = Depends(require_admin)
):
    """Erstellt ein neues Backup auf dem Server."""
    verify_request_csrf(request, admin, csrf_token)
    from services.backup import create_backup_xz
    from services.audit import log_action
    
    b_path = await run_blocking(create_backup_xz)
    await log_action_async(action="backup_create", details=f"Server-Backup erstellt: {b_path.name}", username=admin.get("username"), user_id=admin.get("id"), request=request)
    return redirect(f"{BASE_PATH}/settings?tab=backup&config_success_msg={urlencode(f'Server-Backup {b_path.name} erfolgreich erstellt!')}")

@router.get("/settings/backup/download/{filename}")
async def settings_backup_download(filename: str, request: Request, admin: dict = Depends(require_admin)):
    return await run_blocking(_settings_backup_download_sync, filename)


def _settings_backup_download_sync(filename: str):
    """Lädt ein bestimmtes Server-Backup herunter."""
    from services.backup import get_backup_filepath
    b_path = get_backup_filepath(filename)
    if not b_path:
        raise HTTPException(status_code=404, detail="Backup-Datei nicht gefunden")
    return FileResponse(path=b_path, filename=b_path.name, media_type="application/x-xz")

@router.post("/settings/backup/restore/{filename}")
async def settings_backup_restore_server(
    filename: str, request: Request, csrf_token: str = Form(""), admin: dict = Depends(require_admin)
):
    """Stellt ein auf dem Server gespeichertes Backup wieder her."""
    from services.backup import get_backup_filepath, restore_backup_xz
    from core.storage import list_users, save_users
    from api.deps import get_current_user
    from services.audit import log_action
    
    b_path = await run_blocking(get_backup_filepath, filename)
    if not b_path:
        return redirect(f"{BASE_PATH}/settings?tab=backup&config_error_msg={urlencode('Backup-Datei nicht gefunden')}")

    verify_request_csrf(request, admin, csrf_token)
    current_user = admin
    current_uid = current_user.get("id") if current_user else None
    current_username = current_user.get("username") if current_user else None
    current_hash = current_user.get("password_hash") if current_user else None
    current_role = current_user.get("role", "admin") if current_user else "admin"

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
        
        await log_action_async(action="backup_restore", details=f"Server-Backup wiederhergestellt: {b_path.name}", username=current_username, user_id=current_uid, request=request)
        from services.sync import request_sync_background
        request_sync_background("main")
        return redirect(f"{BASE_PATH}/settings?tab=backup&config_success_msg={urlencode(f'Server-Backup {b_path.name} erfolgreich wiederhergestellt!')}")
    except Exception as e:
        return redirect(f"{BASE_PATH}/settings?tab=backup&config_error_msg={urlencode(f'Restore fehlgeschlagen: {e}')}")

@router.post("/settings/backup/delete/{filename}")
async def settings_backup_delete(
    filename: str, request: Request, csrf_token: str = Form(""), admin: dict = Depends(require_admin)
):
    """Löscht eine Server-Backup-Datei."""
    verify_request_csrf(request, admin, csrf_token)
    from services.backup import delete_server_backup
    from services.audit import log_action
    ok = await run_blocking(delete_server_backup, filename)
    if ok:
        await log_action_async(action="backup_delete", details=f"Server-Backup gelöscht: {filename}", username=admin.get("username"), user_id=admin.get("id"), request=request)
        return redirect(f"{BASE_PATH}/settings?tab=backup&config_success_msg={urlencode(f'Backup {filename} gelöscht.')}")
    return redirect(f"{BASE_PATH}/settings?tab=backup&config_error_msg={urlencode('Fehler beim Löschen des Backups.')}")


@router.get("/audit")
async def audit_dashboard(
    request: Request,
    admin: dict = Depends(require_admin),
    limit: int = 50,
    offset: int = 0,
    action: str | None = None,
    category: str | None = None,
    username: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    search: str | None = None,
):
    return await run_blocking(
        _audit_dashboard_sync, request, admin, limit, offset, action, category,
        username, start_date, end_date, search,
    )


def _audit_dashboard_sync(request, admin, limit, offset, action, category,
                          username, start_date, end_date, search):
    from services.audit import get_logs, ALL_CATEGORIES
    from datetime import datetime
    
    logs, total = get_logs(
        limit=limit,
        offset=offset,
        action=action,
        category=category,
        username=username,
        start_date=start_date,
        end_date=end_date,
        search=search,
    )
    
    return render(
        request, "audit.html",
        active_page="audit",
        wiki=_default_wiki(),
        wikis=list_wikis(include_stats=False),
        logs=logs,
        total=total,
        limit=limit,
        offset=offset,
        action_filter=action,
        category_filter=category,
        search_filter=search,
        user_filter=username,
        start_date=start_date,
        end_date=end_date,
        all_categories=ALL_CATEGORIES,
        now_year=datetime.now().year,
        success_msg=request.query_params.get("success_msg"),
        error_msg=request.query_params.get("error_msg")
    )

@router.post("/audit/prune")
async def audit_prune(request: Request, admin: dict = Depends(require_admin)):
    from services.audit import prune_logs
    form = await request.form()
    try:
        year = int(form.get("year", "2026"))
        month_str = form.get("month", "")
        month = int(month_str) if month_str else None
        
        deleted = prune_logs(year, month)
        details = f"Logs gelöscht vor {month_str + '/' if month_str else ''}{year}"
        await log_action_async(action="audit_prune", details=details, user_id=admin["id"], username=admin["username"], request=request)
        return redirect(f"{BASE_PATH}/audit?success_msg={urlencode(f'{deleted} Log-Einträge erfolgreich gelöscht.')}")
    except Exception as e:
        return redirect(f"{BASE_PATH}/audit?error_msg={urlencode(f'Fehler beim Löschen: {e}')}")


@router.get("/audit/export")
async def audit_export(
    request: Request,
    admin: dict = Depends(require_admin),
    fmt: str = "json",
    action: str | None = None,
    category: str | None = None,
    username: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    search: str | None = None,
):
    return await run_blocking(
        _audit_export_sync, request, admin, fmt, action, category, username,
        start_date, end_date, search,
    )


def _audit_export_sync(request, admin, fmt, action, category, username,
                       start_date, end_date, search):
    from services.audit import get_all_logs, export_logs_csv
    from starlette.responses import Response, JSONResponse
    
    logs = get_all_logs(
        action=action,
        category=category,
        username=username,
        start_date=start_date,
        end_date=end_date,
        search=search,
    )
    
    log_action(action="audit_export", details=f"Audit-Logs exportiert (Format: {fmt}, {len(logs)} Einträge)", user_id=admin["id"], username=admin["username"], request=request)
    
    if fmt == "csv":
        csv_data = export_logs_csv(logs)
        return Response(
            content=csv_data,
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=audit_logs.csv"},
        )
    else:
        return JSONResponse(
            content={"logs": logs, "count": len(logs)},
            headers={"Content-Disposition": "attachment; filename=audit_logs.json"},
        )



@router.get("/wiki/{wiki_name}/{page_name:path}/history")
async def wiki_page_history(wiki_name: str, page_name: str, request: Request):
    await run_blocking(require_login, request)
    from services.history import list_versions
    versions = await run_blocking(list_versions, wiki_name, page_name)
    return JSONResponse(content={"wiki": wiki_name, "slug": page_name, "versions": versions})


@router.get("/wiki/{wiki_name}/{page_name:path}/history/{version_id}")
async def wiki_page_version(wiki_name: str, page_name: str, version_id: str, request: Request):
    await run_blocking(require_login, request)
    from services.history import get_version
    content = await run_blocking(get_version, wiki_name, page_name, version_id)
    if content is None:
        raise HTTPException(status_code=404, detail="Version nicht gefunden")
    return JSONResponse(content={"wiki": wiki_name, "slug": page_name, "version_id": version_id, "content": content})


@router.get("/wiki/{wiki_name}/assets/{asset_path:path}")
async def wiki_bundle_asset(wiki_name: str, asset_path: str):
    """Serve an in-bundle OKF asset without allowing traversal or symlink escape."""
    filepath = await run_blocking(_wiki_bundle_asset_path, wiki_name, asset_path)
    return FileResponse(filepath)


def _wiki_bundle_asset_path(wiki_name: str, asset_path: str) -> Path:
    """Validate the bundle path together in one bounded worker task."""
    from core.paths import is_safe_bundle_file
    from services.okf import resolve_bundle_reference

    root = wiki_path(wiki_name, create=False)
    if not root.is_dir():
        raise HTTPException(status_code=404, detail="Asset not found")
    relative = resolve_bundle_reference(asset_path, bundle_root=root)
    if not relative or any(part.startswith(".") for part in Path(relative).parts):
        raise HTTPException(status_code=404, detail="Asset not found")
    filepath = root / relative
    if not is_safe_bundle_file(filepath, root) or not filepath.is_file() or filepath.suffix.lower() == ".md":
        raise HTTPException(status_code=404, detail="Asset not found")
    return filepath


@router.get("/wiki/{wiki_name}/{page_name:path}")
async def wiki_page(wiki_name: str, page_name: str, request: Request):
    return await _render_page(wiki_name, page_name, request)
