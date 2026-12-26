# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Gemeinsame Web-Helfer (Templates, Redirect, Context).

Stellt die Jinja2Templates-Instanz, Hilfsfunktionen für Redirects/Aborts und
den globalen Template-Context bereit, der jedem Render-Call mitgegeben wird
(Äquivalent zum Flask @app.context_processor).
"""

from datetime import datetime
import hashlib
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from fastapi import Request
from fastapi.exceptions import HTTPException
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from core.config import (
    PROJECT_ROOT,
    APP_NAME,
    APP_EDITION,
    APP_VERSION,
    BASE_PATH,
    load_app_config,
    get_available_languages,
    resolve_lang,
    Translator,
    list_wikis,
)
from services.sync import is_sync_needed
from api.deps import get_current_user


templates = Jinja2Templates(directory=str(PROJECT_ROOT / "templates"))


def _compute_asset_revision() -> str:
    """Fingerprint shipped assets once so every deployment invalidates stale URLs."""
    digest = hashlib.sha256(APP_VERSION.encode("utf-8"))
    static_root = PROJECT_ROOT / "static"
    try:
        for path in sorted(static_root.rglob("*")):
            if not path.is_file():
                continue
            digest.update(path.relative_to(static_root).as_posix().encode("utf-8"))
            with path.open("rb") as asset:
                for chunk in iter(lambda: asset.read(65536), b""):
                    digest.update(chunk)
    except OSError:
        # A partial/static-less installation remains usable with version cache keys.
        return APP_VERSION
    return digest.hexdigest()[:16]


ASSET_REVISION = _compute_asset_revision()
_SYNC_BADGE_TTL_SECONDS = 30.0
_sync_badge_cache: dict[str, tuple[float, bool]] = {}
_sync_badge_refreshing: set[str] = set()
_sync_badge_pending_refresh: set[str] = set()
_sync_badge_lock = threading.Lock()
_sync_badge_workers = ThreadPoolExecutor(
    max_workers=min(6, max(2, (os.cpu_count() or 4) // 2)),
    thread_name_prefix="badge-refresh",
)


def _refresh_sync_badge(wiki: str) -> None:
    try:
        needed = is_sync_needed(wiki)
    except Exception:
        needed = True
    with _sync_badge_lock:
        if wiki in _sync_badge_pending_refresh:
            _sync_badge_pending_refresh.discard(wiki)
            _sync_badge_workers.submit(_refresh_sync_badge, wiki)
            return
        _sync_badge_refreshing.discard(wiki)
        _sync_badge_cache[wiki] = (time.monotonic(), needed)


def _cached_sync_needed(wiki: str) -> bool:
    """Return a cached badge immediately and refresh stale scans in workers."""
    now = time.monotonic()
    with _sync_badge_lock:
        cached = _sync_badge_cache.get(wiki)
        if cached and now - cached[0] < _SYNC_BADGE_TTL_SECONDS:
            return cached[1]
        if wiki not in _sync_badge_refreshing:
            _sync_badge_refreshing.add(wiki)
            _sync_badge_workers.submit(_refresh_sync_badge, wiki)
        # A first visit defaults to "synced" until the bounded worker returns;
        # stale values keep navigation responsive while the refresh is running.
        return cached[1] if cached else False


def invalidate_sync_badge(wiki: str) -> None:
    """Show pending work immediately after a write and refresh in the background."""
    with _sync_badge_lock:
        _sync_badge_cache[wiki] = (time.monotonic(), True)
        if wiki in _sync_badge_refreshing:
            _sync_badge_pending_refresh.add(wiki)
        else:
            _sync_badge_refreshing.add(wiki)
            _sync_badge_workers.submit(_refresh_sync_badge, wiki)


def abort(status_code: int, detail: str = "") -> None:
    """Äquivalent zu Flask abort()."""
    raise HTTPException(status_code=status_code, detail=str(detail))


def redirect(url: str, status_code: int = 302) -> RedirectResponse:
    """Äquivalent zu Flask redirect()."""
    return RedirectResponse(url, status_code=status_code)


def urlencode(value: str) -> str:
    return quote(value)


def base_context(request: Request, wiki: str = "main") -> dict:
    """Globaler Template-Context (Sprache, App-Infos, Wiki-Liste, Sync-Status)."""
    from core.config import wiki_path

    # Page routers already authenticate the request. Reuse that verified
    # snapshot instead of rereading users.json synchronously during rendering.
    current_user = getattr(request.state, "current_user", None)
    if current_user is None:
        current_user = get_current_user(request)
    app_config = load_app_config()
    if current_user and not current_user.get("active", True):
        current_user = None
    # Authenticated users always use their profile language. Cookies and the
    # global default are only fallbacks for anonymous pages.
    if current_user and current_user.get("language"):
        lang = current_user["language"]
    else:
        lang = resolve_lang(
            request.query_params.get("lang"),
            request.cookies.get("llmwiki_lang"),
        )
    _t = Translator(lang)
    csrf_token = ""
    if current_user and current_user.get("id"):
        from core.security import create_csrf_token
        csrf_token = create_csrf_token(current_user["id"])

    if current_user:
        # Sidebar rendering needs only names/slugs; recursive corpus statistics
        # belong to the dashboard and must not run on every page navigation.
        wikis = list_wikis(include_stats=False)
        is_all = wiki in ("all", "__all__")
        if is_all:
            # The wiki index and search are the page-navigation surfaces.
            # Re-rendering every page as a sidebar link makes each response
            # grow linearly with the corpus (multi-megabyte HTML at scale).
            all_pages = []
            wiki_exists = True
            sync_needed = any(_cached_sync_needed(w["slug"]) for w in wikis)
        else:
            all_pages = []
            wiki_exists = any(item.get("slug") == wiki for item in wikis)
            sync_needed = _cached_sync_needed(wiki)
    else:
        # Public auth pages must not enumerate or expose private wiki metadata.
        is_all = False
        wikis = []
        all_pages = []
        wiki_exists = False
        sync_needed = False

    return {
        "request": request,
        "all_pages": all_pages,
        "wikis": wikis,
        "current_wiki": "all" if is_all else wiki,
        "wiki_exists": wiki_exists,
        "now": datetime.now(),
        "app_name": APP_NAME,
        "app_edition": APP_EDITION,
        "app_version": APP_VERSION,
        "asset_revision": ASSET_REVISION,
        "base_path": BASE_PATH,
        "theme": (
            current_user.get("theme")
            if current_user and current_user.get("theme") in {"dark", "light", "oled"}
            else app_config.get("theme", "dark")
        ),
        "syntax_highlighting": app_config.get("syntax_highlighting", True),
        "sync_needed": sync_needed,
        "current_user": current_user,
        "csrf_token": csrf_token,
        "_": _t,
        "current_lang": lang,
        "available_languages": get_available_languages(),
    }


def render(request: Request, template: str, status_code: int = 200, wiki: str = "main", **ctx: object) -> object:
    context = base_context(request, wiki=wiki)
    context.update(ctx)
    context["show_navigation"] = bool(context.get("current_user") and not context.get("hide_nav", False))
    response = templates.TemplateResponse(request, template, context, status_code=status_code)
    # Prevent browser caching of dynamic HTML pages across wiki/frontend updates.
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response
