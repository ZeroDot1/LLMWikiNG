# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Authentifizierungs-Routen (Login, Logout, User- & API-Key-Verwaltung)."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from services.async_utils import run_blocking

import json
import os

from core.config import BASE_PATH, CONFIG_FILE, load_app_config, APP_VERSION, PROJECT_ROOT, _atomic_write
from web import render, redirect, urlencode
from api.deps import require_login, require_admin, verify_request_csrf
from services.audit import log_action, log_action_async, ALL_CATEGORIES
from core.security import verify_password, create_session
from core.storage import (
    list_users,
    create_user,
    get_user,
    get_user_by_name,
    update_user,
    delete_user,
    list_keys,
    create_key,
    delete_key,
    list_mcp_keys,
    create_mcp_key,
    delete_mcp_key,
    update_mcp_key,
)

router = APIRouter(prefix=BASE_PATH)


@router.get("/login")
async def login_form(request: Request):
    if len(await run_blocking(list_users)) == 0:
        return redirect(f"{BASE_PATH}/register")
    cfg = await run_blocking(load_app_config)
    return await run_blocking(
        render,
        request, "login.html",
        active_page="login",
        setup=False,
        error=request.query_params.get("error"),
        hide_nav=True,
        registration_enabled=cfg.get("registration_enabled", True),
    )


@router.post("/login")
async def login_post(request: Request):
    from services.rate_limit import is_rate_limited, record_failure, clear_failures
    client_ip = request.client.host if request.client else "unknown"
    if await run_blocking(is_rate_limited, client_ip):
        await log_action_async(action="login_rate_limited", details=f"IP {client_ip}", request=request)
        return redirect(f"{BASE_PATH}/login?error=Zu+viele+Fehlversuche.+Bitte+warten.")

    form = await request.form()
    username = (form.get("username") or "").strip()
    password = form.get("password") or ""
    users = await run_blocking(list_users)

    # Erstinrichtung: ersten Admin anlegen
    if not users:
        if not username or not password:
            return redirect(f"{BASE_PATH}/login?error=Benutzername+und+Passwort+erforderlich")
        await run_blocking(create_user, username, password, role="admin")
        user = await run_blocking(get_user_by_name, username)
        # Nach Erstanlage: Registrierung automatisch deaktivieren
        from core.config import save_app_config
        await run_blocking(save_app_config, {"registration_enabled": False})
        await log_action_async(action="setup_admin", details=f"Erstes Administrator-Konto erstellt: {username}", user_id=user["id"], username=user["username"], request=request)
        await run_blocking(clear_failures, client_ip)
        return _set_session_and_redirect(user)

    user = await run_blocking(get_user_by_name, username)
    password_valid = (
        await run_blocking(verify_password, password, user["password_hash"])
        if user and user.get("active", True) else False
    )
    if not password_valid:
        await run_blocking(record_failure, client_ip)
        await log_action_async(action="login_failed", details=f"Fehlgeschlagener Login-Versuch für Benutzer: {username}", request=request)
        return redirect(f"{BASE_PATH}/login?error=Login+fehlgeschlagen")

    await run_blocking(clear_failures, client_ip)
    await log_action_async(action="login", details=f"Benutzer erfolgreich angemeldet", user_id=user["id"], username=user["username"], request=request)
    return _set_session_and_redirect(user, request)


def _set_session_and_redirect(user: dict, request: Request | None = None) -> RedirectResponse:
    is_https = request.url.scheme == "https" if request else False
    resp = RedirectResponse(f"{BASE_PATH}/", status_code=303)
    resp.set_cookie(
        "session", create_session(user["id"]),
        httponly=True, samesite="lax", max_age=60 * 60 * 24 * 7, secure=is_https,
    )
    return resp


@router.get("/logout")
async def logout(request: Request, user: dict = Depends(require_login)):
    from fastapi.responses import RedirectResponse

    await run_blocking(log_action, action="logout", details="Benutzer abgemeldet", user_id=user["id"], username=user["username"], request=request)
    resp = RedirectResponse(f"{BASE_PATH}/login", status_code=303)
    resp.delete_cookie("session")
    return resp


@router.get("/users")
async def users_list(request: Request, admin: dict = Depends(require_admin)):
    users = await run_blocking(list_users)
    return await run_blocking(render, request, "users.html", active_page="users", users=users)


@router.post("/users")
async def user_create(request: Request, admin: dict = Depends(require_admin)):
    form = await request.form()
    username = (form.get("username") or "").strip()
    password = form.get("password") or ""
    role = form.get("role") or "editor"
    if not username or not password:
        return redirect(f"{BASE_PATH}/settings?tab=users&error=Benutzername+und+Passwort+erforderlich")
    try:
        await run_blocking(create_user, username, password, role=role)
        await log_action_async(action="user_create", details=f"Benutzer '{username}' mit Rolle '{role}' angelegt", user_id=admin["id"], username=admin["username"], request=request)
    except ValueError as e:
        return redirect(f"{BASE_PATH}/settings?tab=users&error={urlencode(str(e))}")
    return redirect(f"{BASE_PATH}/settings?tab=users&success=Benutzer+angelegt")


@router.post("/users/{user_id}/delete")
async def user_delete(user_id: str, request: Request, admin: dict = Depends(require_admin)):
    if user_id == admin["id"]:
        return redirect(f"{BASE_PATH}/settings?tab=users&error=Du+kannst+dich+nicht+selbst+löschen")
    target_user = await run_blocking(get_user, user_id)
    if not target_user:
        return redirect(f"{BASE_PATH}/settings?tab=users&error=Benutzer+nicht+gefunden")
    target_username = target_user.get("username") or user_id
    if target_user.get("role") == "admin":
        admin_count = sum(1 for u in await run_blocking(list_users) if u.get("role") == "admin")
        if admin_count <= 1:
            return redirect(f"{BASE_PATH}/settings?tab=users&error=Der+letzte+Administrator+kann+nicht+gelöscht+werden")
    await run_blocking(delete_user, user_id)
    await log_action_async(action="user_delete", details=f"Benutzer '{target_username}' gelöscht", user_id=admin["id"], username=admin["username"], request=request)
    return redirect(f"{BASE_PATH}/settings?tab=users&success=Benutzer+gelöscht")


@router.post("/users/{user_id}/edit")
async def user_edit(user_id: str, request: Request, admin: dict = Depends(require_admin)):
    target_user = await run_blocking(get_user, user_id)
    if not target_user:
        return redirect(f"{BASE_PATH}/settings?tab=users&error=Benutzer+nicht+gefunden")

    form = await request.form()
    username = (form.get("username") or "").strip()
    password = form.get("password") or ""
    role = form.get("role") or target_user.get("role") or "viewer"
    active = form.get("active") == "1"

    if not username:
        return redirect(f"{BASE_PATH}/settings?tab=users&error=Benutzername+ist+erforderlich")
    if role not in ("admin", "editor", "viewer"):
        role = "viewer"

    users = await run_blocking(list_users)
    for u in users:
        if u.get("id") != user_id and u.get("username", "").lower() == username.lower():
            return redirect(f"{BASE_PATH}/settings?tab=users&error=Benutzername+bereits+vergeben")

    if user_id == admin["id"]:
        if not active:
            return redirect(f"{BASE_PATH}/settings?tab=users&error=Du+kannst+dich+nicht+selbst+deaktivieren")
        if role != "admin":
            return redirect(f"{BASE_PATH}/settings?tab=users&error=Du+kannst+dir+die+Administratorrolle+nicht+selbst+entziehen")

    if target_user.get("role") == "admin" and (role != "admin" or not active):
        admin_count = sum(1 for u in users if u.get("role") == "admin")
        if admin_count <= 1:
            return redirect(f"{BASE_PATH}/settings?tab=users&error=Es+muss+mindestens+ein+Administrator+bleiben")

    changes = {"username": username, "role": role, "active": active}
    if password:
        changes["password"] = password
    updated = await run_blocking(update_user, user_id, **changes)
    if not updated:
        return redirect(f"{BASE_PATH}/settings?tab=users&error=Benutzer+nicht+gefunden")
    await log_action_async(
        action="user_update",
        details=f"Benutzer '{username}' aktualisiert (Rolle: {role}, aktiv: {'ja' if active else 'nein'})",
        user_id=admin["id"],
        username=admin["username"],
        request=request,
    )
    return redirect(f"{BASE_PATH}/settings?tab=users&success=Benutzer+aktualisiert")


@router.get("/api-keys")
async def api_keys_list(request: Request, admin: dict = Depends(require_admin)):
    keys = await run_blocking(list_keys)
    return await run_blocking(
        render,
        request, "api_keys.html",
        active_page="apikeys",
        keys=keys,
        new_key=None,
        error=request.query_params.get("error"),
        success=request.query_params.get("success"),
    )


@router.post("/api-keys")
async def api_key_create(request: Request, admin: dict = Depends(require_admin)):
    from services.email_sender import load_smtp_config
    from services.lint import run_lint

    form = await request.form()
    name = (form.get("name") or "").strip()
    target_user_id = form.get("user_id") or admin["id"]
    require_password = form.get("require_password") == "on"
    scopes = form.getlist("scopes")
    if not name:
        return redirect(f"{BASE_PATH}/settings?tab=apikeys&error=Name+erforderlich")
    key_obj, raw = await run_blocking(create_key,
        user_id=target_user_id,
        name=name,
        require_password=require_password,
        scopes=scopes,
    )
    await log_action_async(action="api_key_create", details=f"API-Key '{name}' für Benutzer-ID '{target_user_id}' erzeugt", user_id=admin["id"], username=admin["username"], request=request)
    from core.config import MCP_TOOL_GROUPS
    from core.storage import list_mcp_keys
    from services.ai_config import load_ai_config
    smtp_config = await run_blocking(load_smtp_config)
    cfg = await run_blocking(load_app_config)
    health = await run_blocking(run_lint) if cfg.get("health_run_check", False) else {"orphans": [], "missing": [], "stale": [], "missing_raw": [], "issue_count": 0}
    return await run_blocking(render,
        request, "settings.html",
        active_page="settings",
        smtp_config=smtp_config,
        env_user=os.environ.get("GMAIL_USER", ""),
        env_pass_exists=bool(os.environ.get("GMAIL_APP_PASSWORD")),
        audit_config=cfg,
        mcp_config=cfg,
        ai_config=await run_blocking(load_ai_config),
        syntax_highlighting=cfg.get("syntax_highlighting", True),
        all_audit_categories=ALL_CATEGORIES,
        config_success_msg=None,
        config_error_msg=None,
        health_run_check=False,
        health_orphans=health["orphans"],
        health_missing=health["missing"],
        health_stale=health["stale"],
        health_missing_raw=health["missing_raw"],
        health_issue_count=health["issue_count"],
        app_version=APP_VERSION,
        update_available=await run_blocking((PROJECT_ROOT / "update.sh").exists),
        update_log=None,
        users=await run_blocking(list_users),
        keys=await run_blocking(list_keys),
        new_key=raw,
        new_generated_mcp_key=None,
        new_generated_api_key=None,
        registration_enabled=cfg.get("registration_enabled", True),
        server_backups=[],
        mcp_keys=await run_blocking(list_mcp_keys),
        mcp_tool_groups=MCP_TOOL_GROUPS,
        lang=admin.get("language", "de"),
    )


@router.post("/api-keys/{key_id}/delete")
async def api_key_delete(key_id: str, request: Request, admin: dict = Depends(require_admin)):
    await run_blocking(delete_key, key_id)
    await log_action_async(action="api_key_delete", details=f"API-Key-ID '{key_id}' gelöscht", user_id=admin["id"], username=admin["username"], request=request)
    return redirect(f"{BASE_PATH}/settings?tab=apikeys&success=API-Key+gelöscht")


@router.post("/api-keys/delete-all")
async def api_keys_delete_all(request: Request, admin: dict = Depends(require_admin)):
    """Löscht alle API-Keys nach Verifizierung des Admin-Passworts."""
    form = await request.form()
    password = (form.get("password") or "").strip()

    if not password:
        return redirect(f"{BASE_PATH}/settings?tab=apikeys&error=Passwort+erforderlich")

    if not await run_blocking(verify_password, password, admin["password_hash"]):
        return redirect(f"{BASE_PATH}/settings?tab=apikeys&error=Ungültiges+Passwort")

    from core.storage import delete_all_keys
    count = await run_blocking(delete_all_keys)
    await log_action_async(action="api_key_delete_all", details=f"Alle API-Keys gelöscht ({count} Keys)", user_id=admin["id"], username=admin["username"], request=request)
    return redirect(f"{BASE_PATH}/settings?tab=apikeys&success=Alle+{count}+API-Keys+erfolgreich+gelöscht")


@router.post("/api-keys/reveal")

async def api_key_reveal(request: Request, admin: dict = Depends(require_admin)):
    """Verifiziert das Admin-Passwort und gibt den entschlüsselten API-Schlüssel zurück."""
    verify_request_csrf(request, admin)
    try:
        data = await request.json()
        key_id = data.get("key_id")
        password = data.get("password")
    except Exception:
        return JSONResponse({"error": "Ungültiges JSON-Format"}, status_code=400)

    if not key_id or not password:
        return JSONResponse({"error": "Key ID und Passwort erforderlich"}, status_code=400)

    if not await run_blocking(verify_password, password, admin["password_hash"]):
        return JSONResponse({"error": "Ungültiges Passwort"}, status_code=403)

    keys = await run_blocking(list_keys)
    key_obj = next((k for k in keys if k["id"] == key_id), None)
    if not key_obj:
        return JSONResponse({"error": "Schlüssel nicht gefunden"}, status_code=404)

    encrypted = key_obj.get("encrypted_key")
    if not encrypted:
        return JSONResponse({"error": "Dieser Schlüssel wurde vor dem Sicherheitsupdate generiert und kann nicht angezeigt werden. Bitte erstelle einen neuen Schlüssel."}, status_code=400)

    from core.security import decrypt_api_key
    try:
        raw_key = await run_blocking(decrypt_api_key, encrypted)
    except Exception:
        raw_key = None

    if not raw_key:
        return JSONResponse({"error": "Entschlüsselung fehlgeschlagen. Das kryptografische System-Secret (secret_key in config.json) unterscheidet sich vom Secret zum Zeitpunkt der Erstellung dieses Schlüssels."}, status_code=400)

    await log_action_async(action="api_key_reveal", details=f"API-Key '{key_obj.get('name')}' (ID: {key_id}) entschlüsselt und angezeigt", user_id=admin["id"], username=admin["username"], request=request)
    return JSONResponse({"raw_key": raw_key})


@router.post("/system-secret/reveal")
async def system_secret_reveal(request: Request, admin: dict = Depends(require_admin)):
    """Verifiziert das Admin-Passwort und gibt das kryptografische System-Secret zurück."""
    verify_request_csrf(request, admin)
    try:
        data = await request.json()
        password = data.get("password")
    except Exception:
        return JSONResponse({"error": "Ungültiges JSON-Format"}, status_code=400)

    if not password:
        return JSONResponse({"error": "Passwort erforderlich"}, status_code=400)

    if not await run_blocking(verify_password, password, admin["password_hash"]):
        return JSONResponse({"error": "Ungültiges Passwort"}, status_code=403)

    from core.security import SECRET
    await log_action_async(action="system_secret_reveal", details="System-Secret angezeigt", user_id=admin["id"], username=admin["username"], request=request)
    return JSONResponse({"secret": SECRET})


@router.post("/system-secret/regenerate")
async def system_secret_regenerate(request: Request, admin: dict = Depends(require_admin)):
    """Verifiziert das Admin-Passwort, generiert ein neues kryptografisches Secret und speichert es."""
    verify_request_csrf(request, admin)
    try:
        data = await request.json()
        password = data.get("password")
    except Exception:
        return JSONResponse({"error": "Ungültiges JSON-Format"}, status_code=400)

    if not password:
        return JSONResponse({"error": "Passwort erforderlich"}, status_code=400)

    if not await run_blocking(verify_password, password, admin["password_hash"]):
        return JSONResponse({"error": "Ungültiges Passwort"}, status_code=403)

    import secrets
    from core.config import save_app_config
    import core.security

    new_secret = secrets.token_hex(32)
    try:
        await run_blocking(save_app_config, {"secret_key": new_secret})
    except Exception as e:
        return JSONResponse({"error": f"Fehler beim Speichern in config.json: {str(e)}"}, status_code=500)

    # In-Memory-Secret aktualisieren, damit die App das neue Secret direkt verwendet
    core.security.SECRET = new_secret
    # Neue Verschlüsselungsobjekte mit dem neuen Secret instanziieren
    from itsdangerous import URLSafeTimedSerializer
    core.security._signer = URLSafeTimedSerializer(new_secret, salt="llmwikisession")
    core.security._key_cipher = URLSafeTimedSerializer(new_secret, salt="llmwikingapikey")
    core.security._key_cipher_mcp = URLSafeTimedSerializer(new_secret, salt="llmwikingmcpkey")

    await log_action_async(action="system_secret_regenerate", details="System-Secret neu generiert", user_id=admin["id"], username=admin["username"], request=request)
    return JSONResponse({"secret": new_secret, "message": "Geheimnis erfolgreich neu generiert. Hinweis: Zuvor erstellte API-Keys und MCP-Keys sind nicht mehr entschlüsselbar und müssen neu angelegt werden."})



@router.post("/mcp-keys")
async def mcp_key_create(request: Request, admin: dict = Depends(require_admin)):
    form = await request.form()
    name = (form.get("name") or "").strip()
    target_user_id = form.get("user_id") or admin["id"]
    all_tools = form.get("all_tools") == "1"
    
    if all_tools:
        allowed_tools = []
    else:
        allowed_tools = form.getlist("allowed_tools")
        if not allowed_tools:
            selected_groups = form.getlist("tool_groups")
            if selected_groups:
                from core.config import MCP_TOOL_GROUPS
                for g in selected_groups:
                    if g in MCP_TOOL_GROUPS:
                        allowed_tools.extend(MCP_TOOL_GROUPS[g]["tools"])
                allowed_tools = sorted(set(allowed_tools))

    if not name:
        return redirect(f"{BASE_PATH}/settings?tab=apikeys&error=Name+für+MCP-Schlüssel+erforderlich")
    key_obj, raw = await run_blocking(create_mcp_key,
        user_id=target_user_id,
        name=name,
        allowed_tools=allowed_tools,
    )
    await log_action_async(action="mcp_key_create", details=f"MCP-Key '{name}' für Benutzer-ID '{target_user_id}' erzeugt ({len(allowed_tools)} Tools)", user_id=admin["id"], username=admin["username"], request=request)
    return redirect(f"{BASE_PATH}/settings?tab=apikeys&success=MCP-Schlüssel+erzeugt&mcp_new_key={raw}")


@router.post("/mcp-keys/{key_id}/delete")
async def mcp_key_delete(key_id: str, request: Request, admin: dict = Depends(require_admin)):
    await run_blocking(delete_mcp_key, key_id)
    await log_action_async(action="mcp_key_delete", details=f"MCP-Key-ID '{key_id}' gelöscht", user_id=admin["id"], username=admin["username"], request=request)
    return redirect(f"{BASE_PATH}/settings?tab=apikeys&success=MCP-Schlüssel+gelöscht")


@router.post("/mcp-keys/delete-all")
async def mcp_keys_delete_all(request: Request, admin: dict = Depends(require_admin)):
    """Löscht alle MCP-Keys nach Verifizierung des Admin-Passworts."""
    form = await request.form()
    password = (form.get("password") or "").strip()

    if not password:
        return redirect(f"{BASE_PATH}/settings?tab=apikeys&error=Passwort+erforderlich")

    if not await run_blocking(verify_password, password, admin["password_hash"]):
        return redirect(f"{BASE_PATH}/settings?tab=apikeys&error=Ungültiges+Passwort")

    from core.storage import delete_all_mcp_keys
    count = await run_blocking(delete_all_mcp_keys)
    await log_action_async(action="mcp_key_delete_all", details=f"Alle MCP-Keys gelöscht ({count} Keys)", user_id=admin["id"], username=admin["username"], request=request)
    return redirect(f"{BASE_PATH}/settings?tab=apikeys&success=Alle+{count}+MCP-Schlüssel+erfolgreich+gelöscht")


@router.post("/mcp-keys/{key_id}/edit")
async def mcp_key_edit(key_id: str, request: Request, admin: dict = Depends(require_admin)):
    """Bearbeitet Name, Zugeordneten User und Tool-Berechtigungen eines MCP-Keys."""
    form = await request.form()
    name = (form.get("name") or "").strip()
    target_user_id = form.get("user_id") or admin["id"]
    all_tools = form.get("all_tools") == "1"
    active = form.get("active") == "1"
    
    if all_tools:
        allowed_tools = []
    else:
        allowed_tools = form.getlist("allowed_tools")
        if not allowed_tools:
            selected_groups = form.getlist("tool_groups")
            if selected_groups:
                from core.config import MCP_TOOL_GROUPS
                allowed_tools = []
                for g in selected_groups:
                    if g in MCP_TOOL_GROUPS:
                        allowed_tools.extend(MCP_TOOL_GROUPS[g]["tools"])
                allowed_tools = sorted(set(allowed_tools))

    if not name:
        return redirect(f"{BASE_PATH}/settings?tab=apikeys&error=Name+für+MCP-Schlüssel+erforderlich")
        
    updated = await run_blocking(update_mcp_key,
        key_id,
        name=name,
        user_id=target_user_id,
        allowed_tools=allowed_tools,
        active=active
    )
    if updated:
        await log_action_async(action="settings_change", details=f"MCP-Key '{name}' (ID: {key_id[:8]}) aktualisiert ({len(allowed_tools)} Tools)", user_id=admin["id"], username=admin["username"], request=request)
        return redirect(f"{BASE_PATH}/settings?tab=apikeys&success=MCP-Schlüssel+erfolgreich+aktualisiert")
    return redirect(f"{BASE_PATH}/settings?tab=apikeys&error=MCP-Schlüssel+nicht+gefunden")



@router.post("/mcp-keys/reveal")
async def mcp_key_reveal(request: Request, admin: dict = Depends(require_admin)):
    """Verifiziert das Admin-Passwort und gibt den entschlüsselten MCP-Schlüssel zurück."""
    try:
        data = await request.json()
        key_id = data.get("key_id")
        password = data.get("password")
    except Exception:
        return JSONResponse({"error": "Ungültiges JSON-Format"}, status_code=400)

    if not key_id or not password:
        return JSONResponse({"error": "Key ID und Passwort erforderlich"}, status_code=400)

    if not await run_blocking(verify_password, password, admin["password_hash"]):
        return JSONResponse({"error": "Ungültiges Passwort"}, status_code=403)

    keys = await run_blocking(list_mcp_keys)
    key_obj = next((k for k in keys if k["id"] == key_id), None)
    if not key_obj:
        return JSONResponse({"error": "Schlüssel nicht gefunden"}, status_code=404)

    encrypted = key_obj.get("encrypted_key")
    if not encrypted:
        return JSONResponse({"error": "Dieser Schlüssel wurde vor dem Sicherheitsupdate generiert und kann nicht angezeigt werden."}, status_code=400)

    from core.security import decrypt_mcp_key
    try:
        raw_key = await run_blocking(decrypt_mcp_key, encrypted)
    except Exception:
        raw_key = None

    if not raw_key:
        return JSONResponse({"error": "Entschlüsselung fehlgeschlagen. Das System-Secret (secret_key in config.json) unterscheidet sich vom Erstellungszeitpunkt."}, status_code=400)

    await log_action_async(action="mcp_key_reveal", details=f"MCP-Key '{key_obj.get('name')}' (ID: {key_id}) entschlüsselt und angezeigt", user_id=admin["id"], username=admin["username"], request=request)
    return JSONResponse({"raw_key": raw_key})


@router.post("/theme/set")
async def theme_set(request: Request, user: dict = Depends(require_login)):
    form = await request.form()
    verify_request_csrf(request, user, form.get("csrf_token"))
    value = form.get("value", "dark")
    if value not in {"dark", "light", "oled"}:
        value = "dark"
    await run_blocking(update_user, user["id"], theme=value)
    await log_action_async(action="theme_change", details=f"Theme auf '{value}' geändert", user_id=user["id"], username=user["username"], request=request)
    return redirect(f"{BASE_PATH}/settings?tab=theme", status_code=303)
