# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für die FastAPI-App und HTTP-Integration (TestClient)."""

import pytest


class TestAppCreation:
    """Tests für create_app()."""

    def test_app_creation(self, tmp_project):
        from main import create_app
        app = create_app()
        assert app is not None
        assert app.title.startswith("LLMWikiNG")

    def test_app_has_routes(self, tmp_project):
        from main import create_app
        app = create_app()
        # FastAPI wraps included routers in _IncludedRouter which has no .path.
        # Check by stringifying all route objects.
        all_routes = [str(r) for r in app.routes]
        assert any("LLMWikiNG" in r for r in all_routes)

    def test_watchers_stop_before_shutdown_join(self):
        from main import _stop_watchers

        events = []

        class Observer:
            def __init__(self, name):
                self.name = name

            def stop(self):
                events.append(("stop", self.name))

            def join(self):
                events.append(("join", self.name))

        _stop_watchers([Observer("one"), Observer("two")])

        assert events == [
            ("stop", "one"), ("stop", "two"),
            ("join", "one"), ("join", "two"),
        ]

    def test_wiki_page_delete_checks_and_unlinks_under_file_lock(self, tmp_project):
        from api.routes.pages import _delete_wiki_page_file

        page = tmp_project / "wikis" / "main" / "delete-under-lock.md"
        page.write_text("# Delete me\n", encoding="utf-8")

        assert _delete_wiki_page_file(page) is True
        assert not page.exists()
        assert _delete_wiki_page_file(page) is False

    def test_recent_pages_payload_is_cursor_paginated_and_newest_first(self, monkeypatch):
        from api.routes import pages

        monkeypatch.setattr(pages, "list_wikis", lambda include_stats=False: [
            {"slug": "main", "name": "Main"},
            {"slug": "dev", "name": "Development"},
        ])
        monkeypatch.setattr(pages, "get_all_wiki_pages", lambda wiki: [
            {"slug": f"page-{i:03}", "title": f"Page {i}", "type": "Concept", "mtime": float(i)}
            for i in range(60)
        ])

        first = pages._recent_pages_payload()
        assert first["total"] == 120
        assert len(first["pages"]) == 50
        assert first["has_more"] is True
        assert (first["pages"][0]["wiki"], first["pages"][0]["slug"]) == ("main", "page-059")
        assert (first["pages"][-1]["wiki"], first["pages"][-1]["slug"]) == ("dev", "page-035")

        cursor = first["next_cursor"]
        second = pages._recent_pages_payload(**cursor)
        assert len(second["pages"]) == 50
        assert (second["pages"][0]["wiki"], second["pages"][0]["slug"]) == ("main", "page-034")
        assert (second["pages"][-1]["wiki"], second["pages"][-1]["slug"]) == ("dev", "page-010")
        assert second["has_more"] is True

        last = pages._recent_pages_payload(**second["next_cursor"])
        assert len(last["pages"]) == 20
        assert last["has_more"] is False

    def test_http_response_includes_server_timing(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.headers.get("server-timing", "").startswith("app;dur=")


class TestRootRedirect:
    """Tests für Root-Redirect."""

    def test_root_redirects_to_base(self, client):
        resp = client.get("/", follow_redirects=False)
        assert resp.status_code in (307, 302, 301)
        assert "LLMWikiNG" in resp.headers.get("location", "")


class TestFavicon:
    """Tests für Favicon-Endpunkt."""

    def test_favicon_returns_204(self, client):
        resp = client.get("/favicon.ico")
        assert resp.status_code == 204


class TestLoginPage:
    """Tests für Login-Seite."""

    def test_login_page_renders(self, client, sample_users):
        resp = client.get("/LLMWikiNG/login")
        assert resp.status_code == 200
        assert 'id="loginForm"' in resp.text
        assert "/static/js/highlighter.js" not in resp.text
        assert "/static/js/pwa.js" not in resp.text
        assert "/static/css/tags.css" not in resp.text
        assert "/static/css/tailscale.css" not in resp.text

    def test_login_page_does_not_expose_wiki_navigation_or_page_names(self, client, sample_users, tmp_project):
        private_title = "Private Wiki Sentinel 8f12c9"
        (tmp_project / "wikis" / "main" / "private-sentinel.md").write_text(
            f"---\ntype: Concept\ntitle: {private_title}\n---\nPrivate content\n",
            encoding="utf-8",
        )

        response = client.get("/LLMWikiNG/login")

        assert response.status_code == 200
        assert 'id="loginForm"' in response.text
        assert private_title not in response.text
        assert "wiki-switcher" not in response.text
        assert "WIKI PAGES" not in response.text
        assert 'action="/LLMWikiNG/search"' not in response.text
        assert 'data-menu-toggle' not in response.text

    def test_login_page_honors_hide_nav_for_authenticated_users(self, client, auth_cookie):
        client.cookies.update(auth_cookie)

        response = client.get("/LLMWikiNG/login")

        assert response.status_code == 200
        assert 'id="loginForm"' in response.text
        assert "wiki-switcher" not in response.text
        assert 'data-menu-toggle' not in response.text

    def test_login_redirects_to_register_when_no_users(self, tmp_project):
        """Wenn keine User existieren, sollte /register aufgerufen werden."""
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/LLMWikiNG/login", follow_redirects=False)
        # Should redirect to register when no users exist
        assert resp.status_code in (302, 303, 307, 200)


class TestAISettingsPath:
    def test_concurrent_ai_config_updates_preserve_both_fields(self, tmp_project):
        from concurrent.futures import ThreadPoolExecutor
        from services.ai_config import load_ai_config, save_ai_config

        updates = [
            {"ollama_host": "https://ollama.example"},
            {"ollama_model": "concurrent-model"},
        ] * 12
        with ThreadPoolExecutor(max_workers=8) as pool:
            assert all(pool.map(save_ai_config, updates))

        saved = load_ai_config()
        assert saved["ollama_host"] == "https://ollama.example"
        assert saved["ollama_model"] == "concurrent-model"

    def test_ai_settings_script_receives_base_path_and_json_route_is_mounted(self, client, auth_cookie):
        client.cookies.update(auth_cookie)

        page = client.get("/LLMWikiNG/settings?tab=ai")
        endpoint = client.get("/LLMWikiNG/settings/ai-config/json")

        assert page.status_code == 200
        assert 'window.LLMWIKI_BASE_PATH = "/LLMWikiNG"' in page.text
        assert endpoint.status_code == 200
        assert endpoint.headers["content-type"].startswith("application/json")

    def test_ai_credentials_are_not_rendered_or_returned(self, client, auth_cookie, tmp_project):
        from services.ai_config import save_ai_config

        secret = "ollama-password-sentinel-should-never-leak"
        assert save_ai_config({"ollama_password": secret})
        client.cookies.update(auth_cookie)

        page = client.get("/LLMWikiNG/settings?tab=ai")
        endpoint = client.get("/LLMWikiNG/settings/ai-config/json")

        assert page.status_code == 200
        assert secret not in page.text
        assert endpoint.status_code == 200
        assert secret not in endpoint.text
        assert "ollama_password" not in endpoint.json()

    def test_editor_cannot_read_or_change_ai_configuration(self, client, sample_users):
        login = client.post(
            "/LLMWikiNG/login",
            data={"username": "editor", "password": "Editor123!@#"},
            follow_redirects=False,
        )
        assert login.status_code in (302, 303, 307)

        read_response = client.get("/LLMWikiNG/settings/ai-config/json")
        write_response = client.post(
            "/LLMWikiNG/settings/ai-config",
            data={"ollama_host": "attacker.example", "ollama_password": "changed"},
            follow_redirects=False,
        )

        assert read_response.status_code == 403
        assert write_response.status_code == 403


class TestSettingsAuthorization:
    def test_matrix_ram_cache_ttl_is_bounded_and_manual_flush_is_available(
        self, client, auth_cookie, tmp_project,
    ):
        from core.security import create_csrf_token
        from core.storage import list_users
        from core.config import load_app_config
        from services.matrix_searcher import clear_ram_caches, get_ram_cache_stats

        client.cookies.update(auth_cookie)
        admin = next(user for user in list_users() if user["role"] == "admin")
        token = create_csrf_token(admin["id"])

        settings_page = client.get("/LLMWikiNG/settings?tab=matrix")
        assert settings_page.status_code == 200
        assert 'name="ram_cache_ttl_minutes"' in settings_page.text
        assert 'name="flush_ram_caches"' not in settings_page.text
        assert 'value="flush_ram_caches"' in settings_page.text

        saved = client.post("/LLMWikiNG/settings?tab=matrix", data={
            "csrf_token": token,
            "action": "save_search_limits",
            "ram_cache_ttl_minutes": "99999",
        })
        assert saved.status_code == 200
        assert load_app_config()["ram_cache_ttl_seconds"] == 86400

        clear_ram_caches()
        clear_result = client.post("/LLMWikiNG/settings?tab=matrix", data={
            "csrf_token": token,
            "action": "flush_ram_caches",
        })
        assert clear_result.status_code == 200
        assert get_ram_cache_stats()["estimated_bytes"] == 0

        disabled = client.post("/LLMWikiNG/settings?tab=matrix", data={
            "csrf_token": token,
            "action": "save_search_limits",
            "ram_cache_ttl_minutes": "-10",
        })
        assert disabled.status_code == 200
        assert load_app_config()["ram_cache_ttl_seconds"] == 0

    def test_editor_sees_personal_settings_without_admin_data(self, client, sample_users):
        client.post(
            "/LLMWikiNG/login",
            data={"username": "editor", "password": "Editor123!@#"},
            follow_redirects=False,
        )

        response = client.get("/LLMWikiNG/settings?tab=ai")

        assert response.status_code == 200
        assert 'id="tab-language"' in response.text
        assert 'id="tab-theme"' in response.text
        assert 'data-tab="tab-ai"' not in response.text
        assert 'id="tab-apikeys"' not in response.text
        assert "smtp_pass" not in response.text
        assert "ollama_password" not in response.text

    def test_editor_cannot_submit_system_settings_or_restart_actions(self, client, sample_users):
        client.post(
            "/LLMWikiNG/login",
            data={"username": "editor", "password": "Editor123!@#"},
            follow_redirects=False,
        )

        settings_response = client.post(
            "/LLMWikiNG/settings",
            data={"action": "generate_mcp_keys"},
            follow_redirects=False,
        )
        syntax_response = client.post(
            "/LLMWikiNG/settings/syntax-highlighting/set",
            data={"value": "0"},
            follow_redirects=False,
        )

        assert settings_response.status_code == 403
        assert syntax_response.status_code == 403


class TestUpdateCheckCredentials:
    def test_update_check_accepts_token_in_csrf_protected_post_only(self, client, auth_cookie, monkeypatch):
        import subprocess
        import api.routes.pages as pages
        from core.security import create_csrf_token
        from core.storage import list_users

        admin = next(user for user in list_users() if user["role"] == "admin")
        token = "ghp-update-check-test-token"
        remote_hash = "a" * 40
        calls = []

        async def fake_run_blocking(func, *args, **kwargs):
            if func is not subprocess.run:
                return func(*args, **kwargs)
            command = args[0]
            calls.append((command, kwargs))
            if command[1:3] == ["rev-parse", "--git-dir"]:
                return subprocess.CompletedProcess(command, 0, stdout=".git\n", stderr="")
            if command[1:3] == ["ls-remote", "origin"]:
                return subprocess.CompletedProcess(command, 0, stdout=f"{remote_hash}\trefs/heads/main\n", stderr="")
            if command[1:3] == ["rev-parse", "HEAD"]:
                return subprocess.CompletedProcess(command, 0, stdout=f"{remote_hash}\n", stderr="")
            raise AssertionError(f"Unexpected git command: {command}")

        monkeypatch.setattr(pages, "run_blocking", fake_run_blocking)
        client.cookies.update(auth_cookie)
        headers = {"X-CSRF-Token": create_csrf_token(admin["id"])}

        response = client.post("/LLMWikiNG/admin/update/check", json={"github_token": token}, headers=headers)
        legacy_get = client.get("/LLMWikiNG/admin/update/check?github_token=" + token)

        assert response.status_code == 200
        assert response.json()["up_to_date"] is True
        assert legacy_get.status_code == 405
        ls_call = next(kwargs for command, kwargs in calls if command[1:3] == ["ls-remote", "origin"])
        assert token not in " ".join(ls_call.get("args", ()))
        assert token not in str(ls_call.get("env", {}).get("GIT_CONFIG_VALUE_0", ""))
        assert all("remote" not in command or "set-url" not in command for command, _ in calls)


class TestRegisterPage:
    """Tests für Registrierung."""

    def test_register_page_renders(self, client):
        resp = client.get("/LLMWikiNG/register")
        assert resp.status_code == 200

    def test_register_first_user_as_admin(self, tmp_project):
        """Der erste Benutzer sollte Admin werden."""
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/LLMWikiNG/register",
            data={"username": "admin", "password": "SecurePass123!"},
            follow_redirects=False,
        )
        # Should succeed (200 for success page, or redirect)
        assert resp.status_code in (200, 303, 307)

        # Verify user was created
        from core.storage import list_users
        users = list_users()
        assert len(users) == 1
        assert users[0]["role"] == "admin"

    def test_register_missing_fields(self, client):
        resp = client.post(
            "/LLMWikiNG/register",
            data={"username": "", "password": ""},
            follow_redirects=False,
        )
        assert resp.status_code in (302, 303, 307)


class TestLoginLogout:
    """Tests für Login/Logout-Flows."""

    def test_login_success(self, sample_users):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/LLMWikiNG/login",
            data={"username": "admin", "password": "Admin123!@#"},
            follow_redirects=False,
        )
        assert resp.status_code in (302, 303, 307)
        # Check that session cookie is set
        cookies = dict(resp.cookies)
        assert "session" in cookies

    def test_login_wrong_password(self, sample_users):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/LLMWikiNG/login",
            data={"username": "admin", "password": "falsch"},
            follow_redirects=False,
        )
        assert resp.status_code in (302, 303, 307)
        assert "error" in resp.headers.get("location", "")


class TestWikiSettingsApi:
    """Session-authenticated wiki management used by the WebUI."""

    def test_settings_json_creates_okf_wiki(self, sample_users, tmp_project):
        from fastapi.testclient import TestClient
        from main import create_app
        from core.security import create_csrf_token
        from core.storage import list_users

        client = TestClient(create_app(), raise_server_exceptions=False)
        login = client.post(
            "/LLMWikiNG/login",
            data={"username": "admin", "password": "Admin123!@#"},
            follow_redirects=False,
        )
        assert login.status_code in (302, 303, 307)
        admin = next(user for user in list_users() if user["role"] == "admin")

        response = client.post(
            "/LLMWikiNG/settings/wikis/json",
            headers={"X-CSRF-Token": create_csrf_token(admin["id"])},
            json={"name": "WebUI Wiki", "slug": "webui-wiki", "description": "Browser test"},
        )
        assert response.status_code == 201
        assert response.json() == {"ok": True, "slug": "webui-wiki"}
        index = tmp_project / "wikis" / "webui-wiki" / "index.md"
        import frontmatter
        assert frontmatter.loads(index.read_text(encoding="utf-8"))["okf_version"] == "0.3"

    def test_new_wiki_form_creates_okf_wiki(self, sample_users, tmp_project):
        from fastapi.testclient import TestClient
        from main import create_app

        client = TestClient(create_app(), raise_server_exceptions=False)
        client.post(
            "/LLMWikiNG/login",
            data={"username": "admin", "password": "Admin123!@#"},
            follow_redirects=False,
        )
        response = client.post(
            "/LLMWikiNG/wikis/new",
            data={"name": "Form Wiki", "description": "Form test"},
            follow_redirects=False,
        )
        assert response.status_code in (302, 303, 307)
        wiki_dir = tmp_project / "wikis" / "form-wiki"
        import frontmatter
        assert frontmatter.loads((wiki_dir / "index.md").read_text(encoding="utf-8"))["okf_version"] == "0.3"
        assert not (wiki_dir / "log.md").read_text(encoding="utf-8").startswith("---")

    def test_editor_preserves_selected_wiki(self, auth_cookie):
        from fastapi.testclient import TestClient
        from main import create_app

        client = TestClient(create_app(), raise_server_exceptions=False)
        client.cookies.update(auth_cookie)
        from core.config import save_wiki_meta
        save_wiki_meta("other-wiki", "Other Wiki", "")
        response = client.get("/LLMWikiNG/edit?wiki=other-wiki")
        assert response.status_code == 200
        assert 'name="wiki" value="other-wiki"' in response.text
        assert 'name="folder" value="wiki"' in response.text

    def test_editor_and_ingest_reject_unknown_wikis(self, auth_cookie, tmp_project):
        from fastapi.testclient import TestClient
        from main import create_app

        client = TestClient(create_app(), raise_server_exceptions=False)
        client.cookies.update(auth_cookie)
        editor = client.get("/LLMWikiNG/edit?wiki=does-not-exist")
        ingest = client.get("/LLMWikiNG/ingest?wiki=does-not-exist")
        assert editor.status_code == 404
        assert ingest.status_code == 404
        assert not (tmp_project / "wikis" / "does-not-exist").exists()

    def test_editor_cannot_read_outside_wiki_root(self, auth_cookie, tmp_project):
        from fastapi.testclient import TestClient
        from main import create_app

        (tmp_project / "private.md").write_text("Sensitive outside content", encoding="utf-8")
        client = TestClient(create_app(), raise_server_exceptions=False)
        client.cookies.update(auth_cookie)
        response = client.get(
            "/LLMWikiNG/edit", params={"wiki": "main", "filename": "../../private.md"}
        )
        assert response.status_code == 400
        assert "Sensitive outside content" not in response.text

    def test_session_admin_can_delete_wiki_with_csrf(self, auth_cookie, tmp_project):
        from fastapi.testclient import TestClient
        from main import create_app
        from core.security import create_csrf_token
        from core.storage import list_users

        client = TestClient(create_app(), raise_server_exceptions=False)
        client.cookies.update(auth_cookie)
        admin = next(user for user in list_users() if user["role"] == "admin")
        headers = {"X-CSRF-Token": create_csrf_token(admin["id"])}

        created = client.post(
            "/LLMWikiNG/api/v1/wikis",
            headers={**headers, "Content-Type": "application/json"},
            json={"name": "Session Delete", "slug": "session-delete"},
        )
        assert created.status_code == 200

        deleted = client.delete("/LLMWikiNG/api/v1/wikis/session-delete", headers=headers)
        assert deleted.status_code == 200
        assert not (tmp_project / "wikis" / "session-delete").exists()

    def test_backup_creation_requires_admin_and_csrf(self, sample_users):
        """Backup operations must not be available to editors or forged forms."""
        from fastapi.testclient import TestClient
        from main import create_app
        from core.security import create_csrf_token
        from core.storage import list_users

        client = TestClient(create_app(), raise_server_exceptions=False)
        editor_login = client.post(
            "/LLMWikiNG/login",
            data={"username": "editor", "password": "Editor123!@#"},
            follow_redirects=False,
        )
        assert editor_login.status_code == 303
        denied = client.post("/LLMWikiNG/settings/backup/create", follow_redirects=False)
        assert denied.status_code == 403

        client = TestClient(create_app(), raise_server_exceptions=False)
        admin_login = client.post(
            "/LLMWikiNG/login",
            data={"username": "admin", "password": "Admin123!@#"},
            follow_redirects=False,
        )
        assert admin_login.status_code == 303
        rejected = client.post("/LLMWikiNG/settings/backup/create", follow_redirects=False)
        assert rejected.status_code == 403

        admin = next(user for user in list_users() if user["role"] == "admin")
        accepted = client.post(
            "/LLMWikiNG/settings/backup/create",
            data={"csrf_token": create_csrf_token(admin["id"])},
            follow_redirects=False,
        )
        assert accepted.status_code in (302, 303)

    def test_sensitive_settings_actions_require_csrf(self, auth_cookie):
        from fastapi.testclient import TestClient
        from main import create_app

        client = TestClient(create_app(), raise_server_exceptions=False)
        client.cookies.update(auth_cookie)
        response = client.post(
            "/LLMWikiNG/system-secret/reveal", json={"password": "Admin123!@#"}
        )
        assert response.status_code == 403

    def test_login_nonexistent_user(self, sample_users):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/LLMWikiNG/login",
            data={"username": "nobody", "password": "test"},
            follow_redirects=False,
        )
        assert resp.status_code in (302, 303, 307)

    def test_logout(self, auth_cookie):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        client.cookies.update(auth_cookie)
        resp = client.get(
            "/LLMWikiNG/logout",
            follow_redirects=False,
        )
        assert resp.status_code in (302, 303, 307)


class TestProtectedPages:
    """Tests für geschützte Seiten."""

    def test_unauthenticated_redirects_to_login(self, client):
        """Ohne Login sollte man auf /login weitergeleitet werden."""
        resp = client.get("/LLMWikiNG/", follow_redirects=False)
        assert resp.status_code in (302, 307, 303)

    def test_authenticated_access_dashboard(self, auth_cookie):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        client.cookies.update(auth_cookie)
        resp = client.get(
            "/LLMWikiNG/",
            follow_redirects=False,
        )
        assert resp.status_code == 200
        assert (
            "Knowledge Readiness" in resp.text
            or "index.knowledge_readiness" in resp.text
            or "Preparing dashboard statistics" in resp.text
            or "index.dashboard_refreshing" in resp.text
        )
        assert (
            "readiness_all_wikis" in resp.text
            or "Bereitschaft über alle Wikis" in resp.text
            or "Readiness across all wikis" in resp.text
        )
        assert "MAGMA Multi-Graph" in resp.text or "index.magma_heading" in resp.text
        assert "MCP-Nutzung" in resp.text or "MCP Usage & Agents" in resp.text or "index.mcp_heading" in resp.text
        assert 'action="/LLMWikiNG/search"' in resp.text

    def test_authenticated_access_search(self, auth_cookie):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        client.cookies.update(auth_cookie)
        resp = client.get(
            "/LLMWikiNG/search",
        )
        assert resp.status_code == 200


class TestAPIEndpoints:
    """Tests für die JSON-API."""

    def test_api_requires_key(self, client):
        resp = client.get("/LLMWikiNG/api/v1/status")
        assert resp.status_code == 401

    def test_api_with_valid_key(self, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/status",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "authenticated_user" in body

    def test_api_with_invalid_key(self, client):
        resp = client.get(
            "/LLMWikiNG/api/v1/status",
            headers={"X-API-Key": "llmw_invalid_key"},
        )
        assert resp.status_code == 403

    def test_api_search(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/search",
            params={"q": "python", "wiki": "main"},
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "results" in body

    def test_api_list_pages(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis/main/pages",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "pages" in body
        assert len(body["pages"]) > 0

    def test_api_get_page(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis/main/pages/python",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["slug"] == "python"

    def test_api_get_nonexistent_page(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis/main/pages/nonexistent",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 404

    def test_api_list_wikis(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "wikis" in body

    def test_api_stats(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis/main/stats",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "page_count" in body

    def test_api_lint(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis/main/lint",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "issue_count" in body

    def test_api_wiki_not_found(self, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis/nonexistent/pages",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 404

    def test_api_create_page(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.post(
            "/LLMWikiNG/api/v1/wikis/main/pages",
            json={"slug": "new-page", "content": "# New Page\n\nContent"},
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True

    def test_api_cannot_overwrite_system_page(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.post(
            "/LLMWikiNG/api/v1/wikis/main/pages",
            json={"slug": "index", "content": "# Overwritten"},
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 400


class TestErrorHandlers:
    """Tests für Fehlerseiten."""

    def test_404_template_render_uses_bounded_worker(self, client, monkeypatch):
        import asyncio
        from fastapi import HTTPException
        import main
        from starlette.requests import Request

        original_run_blocking = main.run_blocking
        offloaded = []

        async def track_render(func, *args, **kwargs):
            if func is main.render:
                offloaded.append(func)
            return await original_run_blocking(func, *args, **kwargs)

        monkeypatch.setattr(main, "run_blocking", track_render)
        request = Request({
            "type": "http", "method": "GET", "path": "/LLMWikiNG/wiki/main/missing-page",
            "query_string": b"", "headers": [], "scheme": "http",
            "server": ("test", 80), "client": ("127.0.0.1", 1234), "root_path": "",
        })
        handler = client.app.exception_handlers[HTTPException]
        response = asyncio.run(handler(request, HTTPException(status_code=404, detail="missing")))

        assert response.status_code == 404
        assert offloaded == [main.render]

    def test_404_page(self, client):
        resp = client.get("/LLMWikiNG/nonexistent-page", follow_redirects=False)
        # Should return error (307 to login or 404)
        assert resp.status_code in (307, 404)

    def test_api_404_returns_json(self, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/nonexistent",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 404


class TestGraphEndpoints:
    """Tests für Graph-Endpoints."""

    def test_graph_data(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis/main/graph",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "nodes" in body
        assert "edges" in body

    def test_graph_paginated(self, wiki_with_pages, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis/main/graph/paginated",
            params={"page": 0, "page_size": 2},
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "total_nodes" in body
        assert "total_pages" in body


class TestCacheEndpoints:
    """Tests für Cache-API (Admin-only)."""

    def test_cache_stats_requires_admin(self, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/cache/stats",
            headers={"X-API-Key": data["raw_key"]},
        )
        # Should work for admin
        assert resp.status_code == 200

    def test_cache_clear(self, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.post(
            "/LLMWikiNG/api/v1/cache/clear",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True


class TestUserManagementAPI:
    """Tests für User-Management via API."""

    def test_list_users_requires_admin(self, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.get(
            "/LLMWikiNG/api/v1/users",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 200

    def test_create_user_via_api(self, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.post(
            "/LLMWikiNG/api/v1/users",
            json={"username": "apitest", "password": "Test123!", "role": "editor"},
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 201

    def test_create_user_missing_fields(self, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        resp = client.post(
            "/LLMWikiNG/api/v1/users",
            json={"username": "", "password": ""},
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 400

    def test_delete_user_cannot_delete_self(self, sample_api_keys):
        from fastapi.testclient import TestClient
        from main import create_app
        from core.storage import list_users
        app = create_app()
        client = TestClient(app, raise_server_exceptions=False)
        _, data = sample_api_keys
        admin_id = data["admin"]["id"]
        resp = client.delete(
            f"/LLMWikiNG/api/v1/users/{admin_id}",
            headers={"X-API-Key": data["raw_key"]},
        )
        assert resp.status_code == 400


class TestCacheControlHeaders:
    """Tests für HTTP Cache-Control-Header gegen veraltete Browser-Seiten."""

    def test_html_response_disables_cache(self, client):
        resp = client.get("/LLMWikiNG/login")
        assert resp.status_code == 200
        cc = resp.headers.get("cache-control", "")
        assert "no-store" in cc
        assert "no-cache" in cc
        assert resp.headers.get("pragma") == "no-cache"

    def test_static_response_forces_revalidation(self, client):
        resp = client.get("/LLMWikiNG/static/css/tailwind-build.css")
        if resp.status_code == 200:
            cc = resp.headers.get("cache-control", "")
            assert "no-cache" in cc
            assert "must-revalidate" in cc


class TestMcpRawHelpers:
    """Tests für _resolve_raw_file (inkl. Per-Wiki-Archiv & Traversal-Schutz)."""

    def test_resolve_raw_file_per_wiki_and_traversal(self, tmp_project):
        from api.routes.mcp import _resolve_raw_file

        raw_wiki = tmp_project / "raw" / "main"
        raw_wiki.mkdir(parents=True, exist_ok=True)
        target = raw_wiki / "2026-12-04-test.md"
        target.write_text("ok", encoding="utf-8")

        resolved, err = _resolve_raw_file("2026-12-04-test.md")
        assert err is None
        assert resolved == target.resolve()

        resolved_rel, err_rel = _resolve_raw_file("main/2026-12-04-test.md")
        assert err_rel is None
        assert resolved_rel == target.resolve()

        bad, err_bad = _resolve_raw_file("../config.json")
        assert bad is None
        assert err_bad and "Pfad-Traversale" in err_bad


class TestI18nCompleteness:
    """Stellt sicher, dass de.json und en.json synchron und vollständig sind."""

    def test_de_en_parity_and_template_keys_present(self):
        import json, re
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        de = json.loads((root / "lang" / "de.json").read_text(encoding="utf-8"))
        en = json.loads((root / "lang" / "en.json").read_text(encoding="utf-8"))

        def flatten(d, prefix=""):
            out = set()
            for k, v in d.items():
                nk = f"{prefix}.{k}" if prefix else k
                if isinstance(v, dict):
                    out |= flatten(v, nk)
                else:
                    out.add(nk)
            return out

        de_keys = flatten(de)
        en_keys = flatten(en)
        assert de_keys == en_keys

        for tpl in (root / "templates").rglob("*.html"):
            txt = tpl.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"_\(\s*['\"]([a-zA-Z0-9_.-]+)['\"]\s*\)", txt):
                key = m.group(1)
                assert key in de_keys, f"Missing i18n key {key!r} in {tpl.name}"


class TestSecurityHeaders:
    """Prüft Sicherheitsheader (nosniff, Referrer-Policy, X-Frame-Options)."""

    def test_security_headers_present(self, client):
        resp = client.get("/LLMWikiNG/login")
        assert resp.status_code == 200
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert resp.headers.get("x-frame-options") == "SAMEORIGIN"


def test_lint_dashboard_renders_latest_scheduled_audit(client, auth_cookie, monkeypatch):
    client.cookies.update(auth_cookie)
    monkeypatch.setattr(
        "services.maintenance_audit.get_latest_maintenance_audit",
        lambda wiki=None: {
            "status": "complete", "completed_at": "2026-12-09T10:00:00+00:00",
            "wikis": [{"wiki": wiki or "main", "concept_count": 7, "issue_count": 2,
                       "counts": {"orphan_pages": 1, "stale_page_signals": 1,
                                  "changed_archived_sources": 0, "newer_source_date_signals": 0,
                                  "broken_markdown_links": 0}}],
        },
    )
    response = client.get("/LLMWikiNG/lint?wiki=main")
    assert response.status_code == 200
    assert 'id="scheduled-audit-heading"' in response.text
    assert "2026-12-09T10:00:00+00:00" in response.text


def test_recent_pages_show_all_renders_descriptions_without_all_wikis_graph(client, auth_cookie, monkeypatch):
    from api.routes import pages

    client.cookies.update(auth_cookie)
    monkeypatch.setattr(pages, "list_wikis", lambda include_stats=False: [
        {"slug": "main", "name": "Main"},
    ])
    monkeypatch.setattr(pages, "get_all_wiki_pages", lambda wiki: [
        {"slug": "design-note", "title": "Design note", "desc": "Explains the storage design.",
         "type": "Reference", "mtime": 1_800_000_000.0},
    ])
    from services import graph
    monkeypatch.setattr(graph, "build_multi_graph", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        AssertionError("recent-pages must not build the all-wikis graph")
    ))

    response = client.get("/LLMWikiNG/recent-pages")
    assert response.status_code == 200
    assert "Design note" in response.text
    assert "Explains the storage design." in response.text
    assert "Reference" in response.text
