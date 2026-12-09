# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – FastAPI-Dependencies für Authentifizierung.

- get_current_user / require_login: signierte Session-Cookies (Browser-UI)
- get_api_user: API-Key via Header/Query (optional mit Passwort)
"""

import hashlib

from fastapi import HTTPException, Request, BackgroundTasks

from core.config import wiki_path, slugify_wiki, BASE_PATH
from core.security import read_session, verify_password
from core.storage import get_user, get_key_by_hash, list_users


def update_key_last_used(key_id: str):
    from core.storage import update_key, finish_last_used_update
    from datetime import datetime, UTC
    saved = False
    try:
        saved = update_key(
            key_id, last_used=datetime.now(UTC).isoformat(timespec="seconds")
        ) is not None
    finally:
        finish_last_used_update("api", key_id, saved=saved)

def get_current_user(request: Request) -> dict | None:
    uid = read_session(request.cookies.get("session"))
    if not uid:
        return None
    return get_user(uid)


def require_login(request: Request) -> dict:
    user = get_current_user(request)
    # Erstinrichtung: Gibt es noch keine User, zum Register/Setup durchlassen
    if not user or not user.get("active", True):
        no_users = len(list_users()) == 0
        target = f"{BASE_PATH}/register" if no_users else f"{BASE_PATH}/login"
        raise HTTPException(status_code=303, headers={"Location": target})
    request.state.current_user = user
    return user


def require_admin(request: Request) -> dict:
    user = require_login(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administratorrechte erforderlich")
    return user


from core.security import verify_csrf_token


def verify_request_csrf(request: Request, user: dict, token: str | None = None) -> None:
    """Prüft den CSRF-Token bei zustandsverändernden Requests, die über Session-Cookies kommen."""
    if request.headers.get("X-API-Key"):
        return
    token = token or request.headers.get("X-CSRF-Token") or request.headers.get("X-CSRFToken") or request.query_params.get("csrf_token")
    if not token or not verify_csrf_token(token, user["id"]):
        raise HTTPException(status_code=403, detail="CSRF-Token ungültig oder fehlt")


def require_api_admin(request: Request, background_tasks: BackgroundTasks) -> dict:
    """API-Variante: Benutzer muss über gültigen API-Key mit Admin-Rolle kommen."""
    user = get_api_user(request, background_tasks)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administratorrechte erforderlich")
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        verify_request_csrf(request, user)
    return user


def get_api_user(request: Request, background_tasks: BackgroundTasks) -> dict:
    """API-Key Auth via X-API-Key Header (oder Session-Cookie Fallback für Browser-Frontend)."""
    raw = request.headers.get("X-API-Key")

    if raw:
        h = hashlib.sha256(raw.encode()).hexdigest()
        key = get_key_by_hash(h)
        if not key:
            raise HTTPException(status_code=403, detail="Ungültiger API-Key")
        user = get_user(key["user_id"])
        if not user or not user.get("active", True):
            raise HTTPException(status_code=403, detail="Benutzer inaktiv")
        # Optionale Passwort-Pflicht pro Key (Anforderung 4)
        if key.get("require_password"):
            pw = request.headers.get("X-API-Password") or request.query_params.get("api_password")
            if not (pw and verify_password(pw, user["password_hash"])):
                raise HTTPException(status_code=401, detail="API-Passwort erforderlich")
        from core.storage import claim_last_used_update
        if claim_last_used_update("api", key["id"]):
            background_tasks.add_task(update_key_last_used, key["id"])
        return user

    session_user = get_current_user(request)
    if session_user and session_user.get("active", True):
        return session_user

    raise HTTPException(status_code=401, detail="API-Key erforderlich")


def require_api_write(request: Request, background_tasks: BackgroundTasks) -> dict:
    """Authenticate an API/session caller and enforce write scope for API keys."""
    user = get_api_user(request, background_tasks)
    raw = request.headers.get("X-API-Key")
    if raw:
        key = get_key_by_hash(hashlib.sha256(raw.encode()).hexdigest())
        scopes = set((key or {}).get("scopes") or ["read", "write"])
        if not scopes.intersection({"write", "admin"}):
            raise HTTPException(status_code=403, detail="API key requires write scope")
    elif user.get("role") not in {"admin", "editor"}:
        raise HTTPException(status_code=403, detail="Write permission required")
    return user


def require_wiki(wiki_name: str) -> str:
    """Normalisiert den Wiki-Namen und prüft Existenz."""
    slug = slugify_wiki(wiki_name)
    if not wiki_path(slug, create=False).is_dir():
        raise HTTPException(status_code=404, detail=f"Wiki '{wiki_name}' nicht gefunden")
    return slug
