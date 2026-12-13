# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Benutzerregistrierung (GET/POST /register).

Erlaubt die Registrierung des ersten Administrators sowie optionaler weiterer Benutzer (wenn aktiviert).
Generiert automatisch einen Default-API-Key für den neu registrierten Benutzer.
"""

from fastapi import APIRouter, Request, HTTPException
from core.config import BASE_PATH, load_app_config
from core.storage import list_users, register_user, create_key
from web import render, redirect

from services.async_utils import run_blocking

router = APIRouter(prefix=BASE_PATH)

@router.get("/register")
async def register_form(request: Request):
    users = await run_blocking(list_users)
    is_first = len(users) == 0
    cfg = await run_blocking(load_app_config)
    
    if not is_first and not cfg.get("registration_enabled", True):
        return await run_blocking(
            render,
            request, "error.html",
            active_page="error",
            content="<h1>403 – Registrierung deaktiviert</h1><p>Die Registrierung für neue Benutzer wurde vom Administrator deaktiviert.</p>",
            hide_nav=True
        )

    return await run_blocking(
        render,
        request, "register.html",
        active_page="register",
        is_first=is_first,
        error=request.query_params.get("error"),
        hide_nav=True,
    )


@router.post("/register")
async def register_submit(request: Request):
    form = await request.form()
    username = (form.get("username") or "").strip()
    password = (form.get("password") or "").strip()
    
    if not username or not password:
        return redirect(f"{BASE_PATH}/register?error=Benutzername und Passwort sind Pflichtfelder")
        
    try:
        user = await run_blocking(register_user, username, password)
        role = user["role"]
        
        _, raw_key = await run_blocking(create_key, user["id"], "Standard API-Key")
            
        # Erfolgsseite mit API-Key anzeigen (wird nur einmal angezeigt)
        return await run_blocking(render,
            request, "register_success.html",
            active_page="register",
            username=username,
            raw_key=raw_key,
            role=role,
            hide_nav=True
        )
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ValueError as e:
        return redirect(f"{BASE_PATH}/register?error={str(e)}")
    except Exception as e:
        return redirect(f"{BASE_PATH}/register?error=Interner Registrierungsfehler: {str(e)}")
