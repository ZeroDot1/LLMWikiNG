# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Gemeinsame Web-Helfer (Templates, Redirect, Context).

Stellt die Jinja2Templates-Instanz, Hilfsfunktionen für Redirects/Aborts und
den globalen Template-Context bereit, der jedem Render-Call mitgegeben wird
(Äquivalent zum Flask @app.context_processor).
"""

from datetime import datetime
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
from services.wiki import get_all_wiki_pages
from services.sync import is_sync_needed
from api.deps import get_current_user


templates = Jinja2Templates(directory=str(PROJECT_ROOT / "templates"))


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

    current_user = get_current_user(request)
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
        wikis = list_wikis()
        is_all = wiki in ("all", "__all__")
        if is_all:
            aggregated_pages: list[dict] = []
            for w in wikis:
                w_slug = w["slug"]
                for p in get_all_wiki_pages(w_slug):
                    item = dict(p)
                    item["wiki"] = w_slug
                    aggregated_pages.append(item)
            all_pages = aggregated_pages
            wiki_exists = True
            sync_needed = any(is_sync_needed(w["slug"]) for w in wikis)
        else:
            all_pages = get_all_wiki_pages(wiki)
            wiki_exists = wiki_path(wiki, create=False).exists()
            sync_needed = is_sync_needed(wiki)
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
        "base_path": BASE_PATH,
        "theme": load_app_config().get("theme", "dark"),
        "syntax_highlighting": load_app_config().get("syntax_highlighting", True),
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
