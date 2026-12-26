# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – FastAPI-Anwendung und CLI-Entrypoint.

Vollständiger Port von llmWiki.py (Flask) auf FastAPI. Die bestehenden
Jinja-Templates werden wiederverwendet.
"""

import argparse
import asyncio
import os
import time
from contextlib import asynccontextmanager
from html import escape as h_escape

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.staticfiles import StaticFiles
from starlette.responses import HTMLResponse, RedirectResponse, JSONResponse, Response
from services.async_utils import run_blocking

from core.config import (
    PROJECT_ROOT,
    APP_NAME,
    APP_EDITION,
    APP_VERSION,
    BASE_PATH,
    set_default_lang,
    load_app_config,
    get_available_languages,
    migrate_legacy_wiki,
)
from web import templates, render


def require_free_threaded_runtime(*, gil_disabled: int | None = None, gil_enabled: bool | None = None) -> None:
    """Fail fast when production was not launched by a GIL-disabled build."""
    import sys
    import sysconfig

    if gil_disabled is None:
        gil_disabled = sysconfig.get_config_var("Py_GIL_DISABLED")
    if gil_enabled is None:
        gil_status = getattr(sys, "_is_gil_enabled", None)
        gil_enabled = gil_status is None or gil_status()
    if gil_disabled != 1:
        raise RuntimeError("LLMWikiNG requires a free-threaded CPython build (Python 3.15t).")
    if gil_enabled:
        raise RuntimeError("LLMWikiNG requires the GIL to remain disabled; an imported extension enabled it.")

STATIC_DIR = PROJECT_ROOT / "static"


async def _weekly_claim_spot_check_worker():
    """Prepare the weekly sample off the request loop and retry periodically."""
    from services.async_utils import run_blocking
    from services.source_spot_checks import ensure_weekly_claim_sample
    from services.errorlog import append_error

    while True:
        try:
            await run_blocking(ensure_weekly_claim_sample)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await run_blocking(append_error, "claim_spot_check", "Weekly sample generation failed", exc=exc)
        await asyncio.sleep(6 * 60 * 60)


async def _daily_maintenance_audit_worker():
    """Run the persistent structural/source-freshness audit off the request loop."""
    from services.async_utils import run_blocking
    from services.maintenance_audit import run_due_maintenance_audit
    from services.errorlog import append_error

    # Let the server finish startup and accept traffic before scanning the corpus.
    await asyncio.sleep(45)
    while True:
        try:
            await run_blocking(run_due_maintenance_audit)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await run_blocking(append_error, "maintenance_audit", "Daily all-wiki audit failed", exc=exc)
        await asyncio.sleep(60 * 60)


async def _matrix_ram_cache_eviction_worker():
    """Periodically release expired in-memory Matrix search metadata/results."""
    from services.matrix_searcher import evict_expired_caches

    while True:
        await asyncio.sleep(60)
        try:
            await run_blocking(evict_expired_caches)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            from services.errorlog import append_error
            await run_blocking(append_error, "matrix_cache", "RAM cache eviction failed", exc=exc)


async def _matrix_bloom_sidecar_backfill_worker(app_state, data_root):
    """Build missing Matrix Bloom sidecars one stable, locked shard at a time."""
    from services.matrix_bloom import ensure_sidecar

    state = {"state": "scanning", "total": 0, "done": 0, "built": 0, "skipped": 0, "failed": 0}
    app_state.matrix_bloom_backfill = state
    try:
        shards = await run_blocking(lambda: sorted(data_root.glob("*_shard_*.db")))
        state["total"] = len(shards)
        state["state"] = "running"
        for shard in shards:
            try:
                existed = await run_blocking(lambda path=shard: path.with_suffix(".bloom").is_file())
                ready = await run_blocking(ensure_sidecar, shard)
                state["built" if ready and not existed else "skipped" if ready else "failed"] += 1
            except asyncio.CancelledError:
                raise
            except Exception:
                state["failed"] += 1
            state["done"] += 1
            app_state.matrix_bloom_backfill = dict(state)
            await asyncio.sleep(0.005)
        state["state"] = "done"
    except asyncio.CancelledError:
        state["state"] = "stopped"
        raise
    finally:
        app_state.matrix_bloom_backfill = dict(state)


def _stop_watchers(watchers) -> None:
    """Stop all watchdog threads before joining any of them."""
    for observer in watchers:
        observer.stop()
    for observer in watchers:
        observer.join()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """App-Lebenszyklus: beim Start alle Wiki-Indizes neu aufbauen.

    Nach einem Container-/Server-Neustart kann der auf Platte liegende
    ``index.md`` veraltet sein (z. B. weil der letzte Sync den Index nicht
    neu gebaut hat, oder weil ``is_sync_needed`` keine Änderung erkannt hat).
    Da die Web-UI den Index direkt rendert, fehlen dann ingestierte Seiten
    in der Anzeige – obwohl sie auf der Platte vorhanden sind.

    Wir regenerieren daher beim Start **alle** Wiki-Indizes aus den physisch
    vorhandenen Dateien (``regenerate_index`` nutzt die un-cached Variante),
    damit der Index nach jedem Neustart garantiert mit der Realität auf der
    Platte übereinstimmt.
    """
    require_free_threaded_runtime()
    # Zentrales Fehler-Logging aktivieren (data/error.log erfasst jeden Fehler)
    try:
        from services.errorlog import install_file_handler, install_global_hooks

        await run_blocking(install_file_handler)
        install_global_hooks(loop=asyncio.get_running_loop())
    except Exception:
        pass

    try:
        from core.config import list_wikis, load_app_config
        from services.sync import regenerate_index
        from services.errorlog import append_error as _append_error

        wikis, cfg = await asyncio.gather(
            run_blocking(list_wikis),
            run_blocking(load_app_config),
        )
        wikis = wikis or [{"slug": "main"}]
        for w in wikis:
            slug = w.get("slug") or "main"
            try:
                await run_blocking(regenerate_index, slug)
            except Exception as e:  # ein fehlerhaftes Wiki darf den Start nicht blockieren
                await run_blocking(
                    _append_error, "lifespan",
                    f"Index-Regeneration für '{slug}' fehlgeschlagen", exc=e,
                )
                print(f"[lifespan] WARN: Index-Regeneration für '{slug}' fehlgeschlagen: {e}", flush=True)
        print(f"[lifespan] Wiki-Indizes für {len(wikis)} Wiki(s) neu aufgebaut.", flush=True)

        matrix_indexer = None
        if cfg.get("enable_matrix", False):
            try:
                from services.matrix_indexer import MatrixIndexer

                matrix_indexer = MatrixIndexer()
                await matrix_indexer.start()
                app.state.matrix_indexer = matrix_indexer
                print("[lifespan] MatrixIndexer gestartet (Projekt Matrix).", flush=True)
            except Exception as e:
                print(f"[lifespan] WARN: MatrixIndexer-Start übersprungen: {e}", flush=True)

        if cfg.get("enable_watcher", False):
            from services.watcher import start_watchers
            watchers = await run_blocking(
                start_watchers, asyncio.get_running_loop(), matrix_indexer=matrix_indexer
            )
            app.state.watchers = watchers
            print(f"[lifespan] File-Watcher für {len(watchers)} Wiki(s) gestartet.", flush=True)

        from services.sync import register_background_sync_runtime
        register_background_sync_runtime(asyncio.get_running_loop(), matrix_indexer)
    except Exception as e:
        print(f"[lifespan] WARN: Initialisierung übersprungen: {e}", flush=True)

    # Tailscale Auto-Restore (reconnects Tailscale on container restart/recreation)
    try:
        from services.tailscale import auto_restore_on_startup
        asyncio.create_task(auto_restore_on_startup())
    except Exception as e:
        print(f"[lifespan] WARN: Tailscale auto-restore error: {e}", flush=True)

    # MCP Session-Manager (Streamable HTTP Task-Group Management)
    mcp_cm = None
    try:
        from core.config import ENABLE_MCP_SERVER
        from api.routes.mcp import _MCP_AVAILABLE, mcp_server

        if ENABLE_MCP_SERVER and _MCP_AVAILABLE and mcp_server is not None:
            if hasattr(mcp_server, "session_manager") and hasattr(mcp_server.session_manager, "run"):
                mcp_cm = mcp_server.session_manager.run()
                await mcp_cm.__aenter__()
                app.state.mcp_session_manager = mcp_server.session_manager
                print("[lifespan] MCP session_manager gestartet", flush=True)
    except Exception as e:
        print(f"[lifespan] WARN: MCP session_manager: {e}", flush=True)
        mcp_cm = None

    spot_check_worker = asyncio.create_task(
        _weekly_claim_spot_check_worker(), name="weekly-claim-spot-check",
    )
    maintenance_audit_worker = asyncio.create_task(
        _daily_maintenance_audit_worker(), name="daily-wiki-maintenance-audit",
    )
    matrix_cache_eviction_worker = asyncio.create_task(
        _matrix_ram_cache_eviction_worker(), name="matrix-ram-cache-eviction",
    )
    matrix_bloom_backfill_worker = None
    try:
        cfg = await run_blocking(load_app_config)
        if cfg.get("enable_matrix", False):
            from core.config import MATRIX_DATA_ROOT
            # Store progress on app.state for the authenticated stats endpoint.
            matrix_bloom_backfill_worker = asyncio.create_task(
                _matrix_bloom_sidecar_backfill_worker(app.state, MATRIX_DATA_ROOT),
                name="matrix-bloom-sidecar-backfill",
            )
    except Exception as exc:
        print(f"[lifespan] WARN: Matrix Bloom sidecar backfill not started: {exc}", flush=True)
    try:
        yield
    finally:
        for worker in (spot_check_worker, maintenance_audit_worker, matrix_cache_eviction_worker, matrix_bloom_backfill_worker):
            if worker is None:
                continue
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass
        try:
            from services.sync import register_background_sync_runtime
            register_background_sync_runtime(None, None)
        except Exception:
            pass
        watchers = getattr(app.state, "watchers", None)
        if watchers:
            try:
                await run_blocking(_stop_watchers, watchers)
                app.state.watchers = []
            except Exception as e:
                print(f"[lifespan] WARN: File-Watcher-Stop: {e}", flush=True)
        matrix_indexer = getattr(app.state, "matrix_indexer", None)
        if matrix_indexer is not None:
            try:
                await matrix_indexer.stop()
                print("[lifespan] MatrixIndexer gestoppt.", flush=True)
            except Exception as e:
                print(f"[lifespan] WARN: MatrixIndexer-Stop: {e}", flush=True)
        if mcp_cm is not None:
            try:
                await mcp_cm.__aexit__(None, None, None)
            except Exception as e:
                print(f"[lifespan] WARN: MCP shutdown: {e}", flush=True)


def create_app() -> FastAPI:
    app = FastAPI(
        title=f"{APP_NAME} {APP_EDITION}",
        version=APP_VERSION,
        lifespan=lifespan,
        docs_url=f"{BASE_PATH}/docs",
        redoc_url=f"{BASE_PATH}/redoc",
        openapi_url=f"{BASE_PATH}/openapi.json",
    )

    # Templates immer neu laden (auch im Produktionsmodus)
    templates.env.auto_reload = True

    if STATIC_DIR.exists():
        app.mount(f"{BASE_PATH}/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get(f"{BASE_PATH}/manifest.webmanifest", include_in_schema=False)
    async def pwa_manifest():
        scope = f"{BASE_PATH}/"
        return JSONResponse(
            {
                "id": scope,
                "name": f"{APP_NAME} Knowledge Wiki",
                "short_name": "LLMWikiNG",
                "description": "A human- and agent-friendly knowledge wiki.",
                "start_url": f"{scope}?source=pwa",
                "scope": scope,
                "display": "standalone",
                "display_override": ["standalone", "minimal-ui", "browser"],
                "background_color": "#f8fafc",
                "theme_color": "#172554",
                "icons": [
                    {
                        "src": f"{BASE_PATH}/static/images/pwa-icon-192.png",
                        "sizes": "192x192",
                        "type": "image/png",
                        "purpose": "any maskable",
                    },
                    {
                        "src": f"{BASE_PATH}/static/images/pwa-icon-512.png",
                        "sizes": "512x512",
                        "type": "image/png",
                        "purpose": "any maskable",
                    },
                ],
            },
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get(f"{BASE_PATH}/service-worker.js", include_in_schema=False)
    async def pwa_service_worker():
        worker_path = STATIC_DIR / "service-worker.js"
        worker_script = await run_blocking(worker_path.read_text, encoding="utf-8")
        worker_script = worker_script.replace("__APP_VERSION__", APP_VERSION)
        return Response(
            worker_script,
            media_type="application/javascript",
            headers={
                "Service-Worker-Allowed": f"{BASE_PATH}/",
                "Cache-Control": "no-cache",
            },
        )

    SKILLS_DIR = PROJECT_ROOT / "skills"
    if SKILLS_DIR.exists():
        app.mount(f"{BASE_PATH}/skills", StaticFiles(directory=str(SKILLS_DIR)), name="skills")

    from api.routes.pages import router as pages_router
    from api.routes.auth import router as auth_router
    from api.routes.api import router as api_router, wiki_api_router
    from api.routes.register import router as register_router
    from api.routes.matrix import router as matrix_router

    app.include_router(auth_router)
    app.include_router(register_router)
    app.include_router(api_router)
    app.include_router(wiki_api_router)
    app.include_router(matrix_router, prefix=f"{BASE_PATH}/api/v1")
    app.include_router(pages_router)

    @app.get(f"{BASE_PATH}/status")
    @app.get("/status")
    @app.get("/health")
    async def health_check():
        return {"status": "ok", "app": APP_NAME, "version": APP_VERSION}

    from core.config import ENABLE_MCP_SERVER, LLMWIKING_MCP_KEY

    if ENABLE_MCP_SERVER:
        from api.routes.mcp import get_mcp_sse_app, get_mcp_http_app, get_mcp_combined_app, _MCP_AVAILABLE

        if _MCP_AVAILABLE:
            mcp_sse_app = get_mcp_sse_app()
            mcp_http_app = get_mcp_http_app()
            if mcp_sse_app is not None or mcp_http_app is not None:
                from starlette.responses import JSONResponse as StarletteJSON

                class McpApiKeyMiddleware:
                    """Middleware fuer MCP-Endpunkte: Prueft API-Key + MCP-Key.

                    Unterstuetzt zwei Modi:
                    1. Legacy: X-MCP-Key == globale LLMWIKING_MCP_KEY + X-API-Key
                    2. Neu: X-MCP-Key passt zu MCP-Key in mcp_keys.json + X-API-Key desselben Users
                    """
                    def __init__(self, app):
                        self.app = app
                        # Imports auf Modulebene (nur einmalig beim Start)
                        import hashlib as _hl
                        from urllib.parse import parse_qs as _pqs
                        from starlette.responses import JSONResponse as _JSONResponse
                        from core.config import LLMWIKING_MCP_KEY as _mcp_global_key
                        from core.storage import get_key_by_hash as _gkbh
                        from core.storage import get_user as _gu
                        from core.storage import get_mcp_key_by_hash as _gmkbh
                        from core.storage import update_mcp_key as _umk
                        from core.storage import claim_last_used_update as _claim_lu
                        from core.storage import finish_last_used_update as _finish_lu
                        from api.routes.mcp import mcp_allowed_tools_ctx as _mac
                        from api.routes.mcp import mcp_user_ctx as _muc
                        from datetime import datetime as _dt
                        self._hashlib = _hl
                        self._parse_qs = _pqs
                        self._json_response = _JSONResponse
                        self._mcp_global_key = _mcp_global_key
                        self._get_key_by_hash = _gkbh
                        self._get_user = _gu
                        self._get_mcp_key_by_hash = _gmkbh
                        self._update_mcp_key = _umk
                        self._claim_last_used_update = _claim_lu
                        self._finish_last_used_update = _finish_lu
                        self._mcp_allowed_tools_ctx = _mac
                        self._mcp_user_ctx = _muc
                        self._datetime = _dt

                    async def __call__(self, scope, receive, send):
                        path = scope.get("path", "")
                        if scope["type"] == "http" and ("/mcp/" in path or path.endswith("/mcp")) and "/api/" not in path:
                            import core.config as _cfg
                            if not await run_blocking(lambda: _cfg.ENABLE_MCP_SERVER):
                                res = self._json_response({"detail": "MCP-Server deaktiviert"}, status_code=503)
                                await res(scope, receive, send)
                                return

                            headers_dict = dict(scope.get("headers", []))

                            mcp_key_bytes = headers_dict.get(b"x-mcp-key")
                            mcp_key = mcp_key_bytes.decode("utf-8", errors="ignore").strip() if mcp_key_bytes else None
                            if not mcp_key:
                                mcp_key = None

                            api_key_bytes = headers_dict.get(b"x-api-key")
                            api_key = api_key_bytes.decode("utf-8", errors="ignore").strip() if api_key_bytes else None
                            if not api_key:
                                api_key = None

                            if not mcp_key and not api_key:
                                res = self._json_response({"detail": "MCP-Key (X-MCP-Key) oder API-Key (X-API-Key) erforderlich"}, status_code=401)
                                await res(scope, receive, send)
                                return

                            user = None
                            allowed_tools = []

                            # 1. Prüfe per-User MCP-Key
                            if mcp_key:
                                mcp_key_obj = await run_blocking(
                                    self._get_mcp_key_by_hash,
                                    self._hashlib.sha256(mcp_key.encode()).hexdigest(),
                                )
                                if mcp_key_obj:
                                    if api_key:
                                        api_h = self._hashlib.sha256(api_key.encode()).hexdigest()
                                        api_key_obj = await run_blocking(self._get_key_by_hash, api_h)
                                        if not api_key_obj or not api_key_obj.get("active", True) or api_key_obj["user_id"] != mcp_key_obj["user_id"]:
                                            res = self._json_response({"detail": "API-Key und MCP-Key gehoeren nicht demselben Benutzer"}, status_code=403)
                                            await res(scope, receive, send)
                                            return
                                    user = await run_blocking(self._get_user, mcp_key_obj["user_id"])
                                    if not user or not user.get("active", True):
                                        res = self._json_response({"detail": "Benutzer inaktiv"}, status_code=403)
                                        await res(scope, receive, send)
                                        return
                                    allowed_tools = mcp_key_obj.get("allowed_tools") or []
                                    key_id = mcp_key_obj["id"]
                                    if self._claim_last_used_update("mcp", key_id):
                                        from datetime import timezone as _tz
                                        try:
                                            updated = await run_blocking(
                                                self._update_mcp_key,
                                                key_id,
                                                last_used=self._datetime.now(_tz.utc).isoformat(timespec="seconds"),
                                            )
                                        except Exception:
                                            self._finish_last_used_update("mcp", key_id, saved=False)
                                            updated = None
                                        else:
                                            self._finish_last_used_update(
                                                "mcp", key_id, saved=updated is not None
                                            )
                                elif (legacy_mcp_key := await run_blocking(
                                    lambda: _cfg.LLMWIKING_MCP_KEY
                                )) and mcp_key == legacy_mcp_key:
                                    if api_key:
                                        api_h = self._hashlib.sha256(api_key.encode()).hexdigest()
                                        api_key_obj = await run_blocking(self._get_key_by_hash, api_h)
                                        if api_key_obj and api_key_obj.get("active", True):
                                            user = await run_blocking(self._get_user, api_key_obj["user_id"])
                                    allowed_tools = []
                                else:
                                    res = self._json_response({"detail": "Ungültiger MCP-Key"}, status_code=401)
                                    await res(scope, receive, send)
                                    return


                            # 2. Prüfe Legacy Global MCP-Key
                            if not user and mcp_key and self._mcp_global_key:
                                import hmac as _hmac
                                if _hmac.compare_digest(mcp_key, self._mcp_global_key):
                                    if api_key:
                                        api_h = self._hashlib.sha256(api_key.encode()).hexdigest()
                                        db_key = await run_blocking(self._get_key_by_hash, api_h)
                                        if not db_key or not db_key.get("active", True):
                                            res = self._json_response({"detail": "Ungueltiger API-Key (X-API-Key)"}, status_code=401)
                                            await res(scope, receive, send)
                                            return
                                        user = await run_blocking(self._get_user, db_key["user_id"])
                                    else:
                                        user = {"id": "global_mcp", "username": "mcp_admin", "role": "admin"}
                                    allowed_tools = []

                            # 3. Fallback: Reiner API-Key (z.B. von REST/Standard Clients)
                            if not user and api_key and not mcp_key:
                                api_h = self._hashlib.sha256(api_key.encode()).hexdigest()
                                db_key = await run_blocking(self._get_key_by_hash, api_h)
                                if db_key and db_key.get("active", True):
                                    user = await run_blocking(self._get_user, db_key["user_id"])
                                    allowed_tools = []

                            if not user or not user.get("active", True):
                                res = self._json_response({"detail": "Ungueltige Authentifizierung fuer MCP"}, status_code=401)
                                await res(scope, receive, send)
                                return

                            if "state" not in scope:
                                scope["state"] = {}
                            scope["state"]["mcp_user"] = user
                            scope["state"]["mcp_allowed_tools"] = allowed_tools
                            scope["user"] = user

                            _allowed_token = self._mcp_allowed_tools_ctx.set(allowed_tools)
                            _user_token = self._mcp_user_ctx.set(user)

                            try:
                                await self.app(scope, receive, send)
                            except Exception as e:
                                name = type(e).__name__
                                if name in ("ClosedResourceError", "BrokenResourceError", "ClientDisconnect"):
                                    return
                                raise
                            finally:
                                self._mcp_user_ctx.reset(_user_token)
                                self._mcp_allowed_tools_ctx.reset(_allowed_token)
                            return

                        await self.app(scope, receive, send)

                app.add_middleware(McpApiKeyMiddleware)
                # MCP-Endpoints: Streamable HTTP (/mcp/http) + SSE (/mcp)
                # WICHTIG: Der Streamable-HTTP-Mount MUSS VOR dem SSE-Mount
                # registriert werden. Starlette-Mounts matchen per Präfix in
                # Registrierungsreihenfolge – ein zuerst registrierter
                # /mcp-Mount würde sonst alle /mcp/http*-Pfade abfangen und
                # diese mit 404 beantworten (Streamable HTTP unerreichbar).
                mcp_http_app = get_mcp_http_app()
                if mcp_http_app is not None:
                    # Streamable-HTTP als ROUTE statt Mount registrieren.
                    # Ein Starlette-Mount kompiliert path + "/{path:path}" und
                    # verlangt damit einen Slash nach dem Mount-Pfad: "/mcp/http"
                    # (ohne trailing slash) matcht den Mount NICHT, fällt in den
                    # SSE-Mount und endet als 404. Der SDK-Client (mcp 1.29+)
                    # ruft den Endpunkt aber exakt ohne trailing slash auf.
                    # Die Route matcht den exakten Pfad (redirect_slashes sorgt
                    # für "/mcp/http/" → 307 auf "/mcp/http"), der Wrapper setzt
                    # scope["path"] auf "/" (streamable_http_path des SDKs).
                    from starlette.routing import Route as _Route

                    class _McpHttpPathNormalize:
                        def __init__(self, _app):
                            self._app = _app

                        async def __call__(self, scope, receive, send):
                            if scope["type"] == "http":
                                p = scope.get("path", "")
                                if p in (f"{BASE_PATH}/mcp/http", f"{BASE_PATH}/mcp/http/"):
                                    scope = dict(scope)
                                    scope["path"] = "/"
                            await self._app(scope, receive, send)

                    app.add_route(
                        f"{BASE_PATH}/mcp/http",
                        _McpHttpPathNormalize(mcp_http_app),
                        methods=["GET", "POST", "DELETE", "PUT", "OPTIONS"],
                        name="mcp_http",
                    )

                mcp_sse_app = get_mcp_sse_app()
                if mcp_sse_app is not None:
                    # Wrapper: Fange /mcp/ (root des Mounts) ab → /mcp/sse
                    # Starlette-Mount leitet /mcp (ohne /) auf /mcp/ weiter.
                    # Der SSE-App fehlt ein Root-Handler → 404 ohne diesen Wrapper.
                    from starlette.responses import RedirectResponse as _Redirect

                    class _McpRootRedirect:
                        def __init__(self, _app, _mount_path):
                            self._app = _app
                            self._mount_path = _mount_path

                        async def __call__(self, scope, receive, send):
                            if scope["type"] == "http":
                                p = scope.get("path", "")
                                if p in ("", "/"):
                                    resp = _Redirect(url=f"{self._mount_path}/sse")
                                    await resp(scope, receive, send)
                                    return
                            await self._app(scope, receive, send)

                    mcp_sse_app = _McpRootRedirect(mcp_sse_app, f"{BASE_PATH}/mcp")
                    app.mount(f"{BASE_PATH}/mcp", mcp_sse_app, name="mcp")
        else:
            # MCP-Paket nicht installiert – Deaktivierung laut protokollieren,
            # damit fehlende Abhaengigkeiten (pip install -r requirements.txt)
            # auf dem Server nicht stillschweigend uebersehen werden.
            try:
                from services.errorlog import append_error
                append_error(
                    "mcp",
                    "MCP-Server deaktiviert: Python-Paket 'mcp' ist nicht installiert. "
                    "Bitte 'pip install -r requirements.txt' ausfuehren.",
                    request=None,
                    extra=f"ENABLE_MCP_SERVER={ENABLE_MCP_SERVER}",
                )
            except Exception:
                print(
                    "[LLMWikiNG] Warnung: MCP-Server deaktiviert – "
                    "Python-Paket 'mcp' nicht installiert. "
                    "Bitte 'pip install -r requirements.txt' ausfuehren.",
                    flush=True,
                )

    # Komfort: Root auf BASE_PATH umleiten (App liegt unter /LLMWikiNG)
    @app.get("/")
    async def _root_redirect():
        return RedirectResponse(url=f"{BASE_PATH}/")

    @app.get("/favicon.ico")
    async def _favicon():
        from starlette.responses import Response

        return Response(status_code=204)

    # Bestehendes wiki/ → wikis/main/ migrieren (einmalig)
    try:
        migrate_legacy_wiki()
    except Exception:
        pass

    # Alle Konfigurationsstandards dauerhaft in config.json sicherstellen,
    # damit jeder Schlüssel (inkl. audit_enabled, audit_disabled_categories)
    # sofort auf Disk vorhanden ist und nicht nur als In-Memory-Default existiert.
    try:
        from core.config import save_app_config
        save_app_config({})   # leeres Dict → load_app_config() füllt alle Defaults ein
    except Exception:
        pass

    # ResponseGuardMiddleware – verhindert doppelte http.response.start
    # Problem: Wenn waehrend eines SSE-Streams (MCP) ein Fehler auftritt,
    # versucht Starlettes ServerErrorMiddleware eine neue Fehler-Antwort zu
    # senden. Da der SSE-Stream aber bereits http.response.start gesendet
    # hat, fuehrt ein zweiter Aufruf zu:
    #   RuntimeError: Expected ASGI message 'http.response.body',
    #                but got 'http.response.start'
    # Loesung: Wir wrappen den send-Callable und unterdruecken das zweite
    # http.response.start, wenn bereits eines gesendet wurde.

    class _ResponseGuardMiddleware:
        """ASGI-Middleware, die doppelte http.response.start verhindert."""

        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return

            _response_started = False
            _request_started_at = time.perf_counter()
            _original_send = send
            _req_path = scope.get("path", "")

            async def _guarded_send(message):
                nonlocal _response_started
                if message.get("type") == "http.response.start":
                    if _response_started:
                        # Suppression beibehalten, aber ohne Console-Lärm.
                        return
                    _response_started = True
                    headers = list(message.get("headers") or [])
                    existing_keys = {k.lower() for k, _ in headers}
                    if b"server-timing" not in existing_keys:
                        elapsed_ms = (time.perf_counter() - _request_started_at) * 1000
                        headers.append((b"server-timing", f"app;dur={elapsed_ms:.2f}".encode("ascii")))
                    if b"x-content-type-options" not in existing_keys:
                        headers.append((b"x-content-type-options", b"nosniff"))
                    if b"referrer-policy" not in existing_keys:
                        headers.append((b"referrer-policy", b"strict-origin-when-cross-origin"))
                    if b"x-frame-options" not in existing_keys:
                        headers.append((b"x-frame-options", b"SAMEORIGIN"))
                    if b"cache-control" not in existing_keys:
                        if _req_path.startswith(f"{BASE_PATH}/static/"):
                            query = scope.get("query_string", b"").decode("latin-1")
                            has_asset_revision = any(
                                item.partition("=")[0] == "v" for item in query.split("&")
                            )
                            cache_policy = (
                                b"public, max-age=31536000, immutable"
                                if has_asset_revision else b"no-cache, must-revalidate"
                            )
                            headers.append((b"cache-control", cache_policy))
                        elif any(
                            k.lower() == b"content-type" and b"text/html" in v.lower()
                            for k, v in headers
                        ):
                            headers.extend([
                                (b"cache-control", b"no-store, no-cache, must-revalidate, max-age=0"),
                                (b"pragma", b"no-cache"),
                                (b"expires", b"0"),
                            ])
                    message["headers"] = headers
                await _original_send(message)

            await self.app(scope, receive, _guarded_send)

    from starlette.middleware.gzip import GZipMiddleware

    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(_ResponseGuardMiddleware)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        # Redirect-Statuscodes (301/302/303/307/308) mit Location-Header ausführen
        if exc.status_code in (301, 302, 303, 307, 308) and exc.headers:
            location = exc.headers.get("location") or exc.headers.get("Location")
            if location:
                return RedirectResponse(url=location, status_code=exc.status_code)

        if request.url.path.startswith(f"{BASE_PATH}/api/v1"):
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

        if exc.status_code == 404:
            return await run_blocking(
                render,
                request,
                "page.html",
                status_code=exc.status_code,
                active_page="404",
                page_title="Seite nicht gefunden",
                content=(
                    f"<h1>404 – Seite nicht gefunden</h1>"
                    f"<p>{h_escape(str(exc.detail))}</p>"
                    f'<p><a href="{BASE_PATH}/">Zur Startseite</a></p>'
                ),
            )
        return HTMLResponse(
            f"<h1>{exc.status_code}</h1><p>{h_escape(str(exc.detail))}</p>",
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def server_error_handler(request: Request, exc: Exception):
        import traceback
        tb = traceback.format_exc()
        print(f"Exception caught in server_error_handler:\n{tb}", flush=True)
        try:
            from services.errorlog import append_error
            await run_blocking(
                append_error, "http", f"{request.method} {request.url.path}", exc=exc, request=request
            )
        except Exception as log_ex:
            print(f"Failed to write to error.log: {log_ex}", flush=True)

        # MCP-SSE-Endpunkte: Bei laufendem SSE-Stream wurde bereits
        # http.response.start gesendet. Eine zweite Antwort wuerde einen
        # ASGI-Protokollfehler ausloesen. Wir antworten nur mit JSON.
        if "/mcp/" in request.url.path:
            return JSONResponse(
                status_code=500,
                content={"detail": "Interner Server-Fehler im MCP-Endpunkt"},
            )

        if request.url.path.startswith(f"{BASE_PATH}/api/v1"):
            return JSONResponse(status_code=500, content={"detail": "Interner Server-Fehler"})

        from core.config import resolve_lang, Translator
        lang = await run_blocking(
            resolve_lang,
            request.query_params.get("lang"),
            request.cookies.get("llmwiki_lang"),
        )
        _t = await run_blocking(Translator, lang)
        title = _t("500_title") or "Server-Fehler"
        heading = _t("500_heading") or "500 – Interner Server-Fehler"
        detail = _t("500_detail") or "Bitte Logs prüfen."

        return await run_blocking(
            render,
            request,
            "page.html",
            status_code=500,
            active_page="500",
            page_title=title,
            content=f"<h1>{heading}</h1><p>{detail}</p><pre style='font-size:10px; text-align:left; background:#222; color:#fff; p:10px; overflow:auto;'>{tb}</pre>",
        )

    return app


app = create_app()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=f"{APP_NAME} {APP_EDITION} – Lokaler Wiki-Webserver (FastAPI)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Beispiele:\n"
            "  ./start.sh                       # Port 8080, Sprache aus config.json\n"
            "  ./start.sh --port 9090           # Anderer Port\n"
            "  ./start.sh -p 9090 -d            # Debug + Port 9090\n"
            "  ./start.sh --lang en             # Englisch als Startsprache\n"
            "  ./start.sh --lang de -H 127.0.0.1\n"
        ),
    )
    parser.add_argument("--port", "-p", type=int, default=8080, help="Port (Standard: 8080)")
    parser.add_argument("--host", "-H", default="0.0.0.0", help="Host (Standard: 0.0.0.0)")
    parser.add_argument("--debug", "-d", action="store_true", help="Debug-Modus (Auto-Reload)")
    parser.add_argument("--lang", "-l", default=None, help="Startsprache (z. B. de, en) – überschreibt config.json")
    parser.add_argument(
        "--forwarded-allow-ips",
        default="*",
        help="IPs/Netze, denen Proxy-Header (X-Forwarded-*) vertraut wird "
             "(Standard: '*' = alle, z. B. für LAN/Reverse-Proxy). "
             "Setze auf die Proxy-IP für mehr Sicherheit.",
    )
    args = parser.parse_args()

    # Sprache ermitteln: CLI-Argument überschreibt config.json
    cfg = load_app_config()
    if args.lang:
        lang = args.lang
    else:
        lang = cfg.get("language") or "de"
    available = get_available_languages()
    if lang not in available:
        print(f"  [WARN] Sprache '{lang}' nicht in lang/ gefunden, Fallback auf Deutsch.")
        lang = "de"
    set_default_lang(lang)

    print(f"\n{'='*60}")
    print(f"  {APP_NAME}")
    print(f"  {APP_EDITION}")
    print(f"  Version {APP_VERSION}")
    print(f"{'='*60}")
    print(f"  Wiki directory:    {PROJECT_ROOT / 'wikis'}")
    print(f"  Rohquellen:        {PROJECT_ROOT / 'raw'}")
    print(f"  Startsprache:      {lang} ({available.get(lang, lang)})")
    print(f"  Betriebsmodus:     {'Entwicklung (Auto-Reload)' if args.debug else 'Produktion (uvicorn)'}")
    print(f"  Server startet     http://{args.host}:{args.port}")
    print(f"  Drücke Strg+C zum Beenden")
    print(f"{'='*60}\n")

    import uvicorn

    # Stellt sicher, dass der (Reloader-)Subprozess das backend/-Paket findet
    backend_dir = str(PROJECT_ROOT / "backend")
    existing = os.environ.get("PYTHONPATH", "")
    os.environ["PYTHONPATH"] = backend_dir + (f"{os.pathsep}{existing}" if existing else "")

    uvicorn.run(
        "main:app",
        host=args.host,
        port=args.port,
        log_level="debug" if args.debug else "info",
        reload=args.debug,
        # Proxy-Header (X-Forwarded-For/Host/Proto) verarbeiten, damit der
        # Server korrekt hinter einem Reverse-Proxy (nginx, Traefik, Synology)
        # läuft. forwarded_allow_ips="*" akzeptiert LAN-/Docker-Hosts und
        # verhindert den harten 421-"Invalid Host header"-Fehler bei Zugriff
        # über die LAN-IP (z. B. 192.168.x.x) – wichtig für MCP-SSE-Clients.
        proxy_headers=True,
        forwarded_allow_ips=args.forwarded_allow_ips,
    )


if __name__ == "__main__":
    main()
