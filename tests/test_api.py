# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Umfangreiche API-Tests (JSON API + Direct Ingest API).

Testet alle in SKILL.md dokumentierten Endpunkte:
- A. Direktes Wiki-Management (Ingest, Sync)
- B. Standard API v1 (Pages, Search, Graph, Stats, Lint)
- C. System-, Admin- & Cache-Routen
- D. User- & API-Key-Management

Jeder Test arbeitet im isolierten tmp_project mit eigenen Usern/Keys.
"""

import io
import json
import sys
import time
from pathlib import Path

import pytest


# ─── Hilfsfunktionen ──────────────────────────────────────────────────────────


def _create_test_wiki(client, tmp_path: Path, slug: str = "testwiki"):
    """Erstellt ein Wiki (Verzeichnis + wikis.json-Eintrag + index.md)."""
    from core.config import save_wiki_meta
    wiki_dir = tmp_path / "wikis" / slug
    wiki_dir.mkdir(parents=True, exist_ok=True)
    (wiki_dir / "index.md").write_text(
        "---\ntype: System\ntitle: Index\n---\n# Index\n",
        encoding="utf-8",
    )
    # In wikis.json registrieren damit list_wikis() es findet
    save_wiki_meta(slug, slug.replace("-", " ").title(), f"Test-Wiki {slug}")
    return slug


def _make_api_key(client, tmp_path: Path, name: str = "test-key",
                  require_password: bool = False,
                  scopes: list | None = None) -> str:
    """Erstellt einen Admin-API-Key über die V1-API und gibt den rohen Key zurück."""
    import core.storage as storage
    users = storage.list_users()
    admin = next(u for u in users if u["role"] == "admin")
    scopes = scopes or ["read", "write"]
    _, raw_key = storage.create_key(
        admin["id"], name, require_password=require_password, scopes=scopes
    )
    return raw_key


def _make_editor_key(client, tmp_path: Path) -> str:
    """Erstellt einen Editor-API-Key."""
    import core.storage as storage
    users = storage.list_users()
    editor = next(u for u in users if u.get("role") == "editor")
    _, raw_key = storage.create_key(editor["id"], "editor-key", scopes=["read"])
    return raw_key


def test_context_pack_rest_endpoint_returns_bounded_context(api_env, monkeypatch):
    _, admin_key, _, client = api_env
    from core.config import save_wiki_meta
    from core.config import WIKIS_ROOT
    (WIKIS_ROOT / "main").mkdir(parents=True, exist_ok=True)
    save_wiki_meta("main", "Main", "")

    observed_pack_limits = {}

    async def fake_pack(wiki, query, **kwargs):
        observed_pack_limits.update(kwargs)
        return {"wiki": wiki, "query": query, "used_tokens": 80, "max_tokens": kwargs["max_tokens"], "pages": [], "context_markdown": "test"}

    monkeypatch.setattr("services.magma_retrieval.pack_context_for_query", fake_pack)
    response = client.post(
        "/LLMWikiNG/api/v1/wikis/main/context-pack",
        headers={"X-API-Key": admin_key},
        json={"query": "matrix retrieval", "max_tokens": 256},
    )
    assert response.status_code == 200, response.text
    assert response.json()["context_markdown"] == "test"
    assert response.json()["max_tokens"] == 256

    defaults = client.post(
        "/LLMWikiNG/api/v1/wikis/main/context-pack",
        headers={"X-API-Key": admin_key},
        json={"query": "matrix retrieval"},
    )
    assert defaults.status_code == 200
    assert defaults.json()["max_tokens"] == 8000
    assert observed_pack_limits == {"max_tokens": 8000, "hops": 1, "limit": 16}


def test_context_pack_rest_rejects_empty_query(api_env):
    _, admin_key, _, client = api_env
    from core.config import save_wiki_meta, WIKIS_ROOT
    (WIKIS_ROOT / "main").mkdir(parents=True, exist_ok=True)
    save_wiki_meta("main", "Main", "")
    response = client.post(
        "/LLMWikiNG/api/v1/wikis/main/context-pack",
        headers={"X-API-Key": admin_key}, json={"query": " "},
    )
    assert response.status_code == 400


# ─── Fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture()
def api_env(tmp_project, sample_users):
    """Bereitet Testumgebung mit Admin + Editor User und API-Keys vor.

    Gibt (tmp_path, admin_key, editor_key, client) zurück.
    """
    from fastapi.testclient import TestClient
    from main import create_app
    from services.cache import get_cache
    get_cache().clear()

    app = create_app()
    client = TestClient(app, raise_server_exceptions=False)

    admin_key = _make_api_key(client, tmp_project, "admin-key")
    editor_key = _make_editor_key(client, tmp_project)

    return tmp_project, admin_key, editor_key, client


# A. AUTHENTIFIZIERUNG


class TestApiAuth:
    """API-Key Authentifizierungstests."""

    def test_no_key_returns_401(self, api_env):
        _, _, _, client = api_env
        resp = client.get("/LLMWikiNG/api/v1/wikis")
        assert resp.status_code == 401

    def test_invalid_key_returns_403(self, api_env):
        _, _, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis",
            headers={"X-API-Key": "llmw_ungueltig123"},
        )
        assert resp.status_code == 403

    def test_valid_key_returns_200(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "wikis" in data

    def test_key_via_query_param(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(f"/LLMWikiNG/api/v1/wikis?api_key={admin_key}")
        assert resp.status_code == 401

    def test_editor_cannot_access_admin_endpoint(self, api_env):
        _, _, editor_key, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/users",
            headers={"X-API-Key": editor_key},
        )
        assert resp.status_code == 403


# B. WIKI-MANAGEMENT (V1 API)


class TestWikiManagement:
    """Tests für Wiki-Liste, Erstellung, Bearbeitung, Löschung."""

    def test_list_wikis(self, api_env):
        tmp_path, admin_key, _, client = api_env
        _create_test_wiki(client, tmp_path, "alpha")
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "wikis" in data
        slugs = [w["slug"] for w in data["wikis"]]
        assert "alpha" in slugs

    def test_create_wiki(self, api_env):
        tmp_path, admin_key, _, client = api_env
        resp = client.post(
            "/LLMWikiNG/api/v1/wikis",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"name": "Neues Wiki", "slug": "neues-wiki", "description": "Test"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["slug"] == "neues-wiki"
        wiki_dir = tmp_path / "wikis" / "neues-wiki"
        assert (wiki_dir / "index.md").exists()
        assert (wiki_dir / "log.md").exists()
        import frontmatter
        index_metadata = frontmatter.loads((wiki_dir / "index.md").read_text(encoding="utf-8")).metadata
        assert index_metadata["okf_version"] == "0.3"
        assert index_metadata["title"] == "Neues Wiki"
        assert index_metadata["description"] == "Test"
        assert not (wiki_dir / "log.md").read_text(encoding="utf-8").startswith("---")

    def test_create_wiki_duplicate_returns_409(self, api_env):
        tmp_path, admin_key, _, client = api_env
        _create_test_wiki(client, tmp_path, "dup")
        resp = client.post(
            "/LLMWikiNG/api/v1/wikis",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"name": "Duplikat", "slug": "dup"},
        )
        assert resp.status_code == 409

    def test_create_wiki_missing_fields_returns_400(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.post(
            "/LLMWikiNG/api/v1/wikis",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"name": ""},
        )
        assert resp.status_code == 400

    def test_update_wiki_metadata(self, api_env):
        tmp_path, admin_key, _, client = api_env
        _create_test_wiki(client, tmp_path, "updatable")
        resp = client.put(
            "/LLMWikiNG/api/v1/wikis/updatable",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"name": "Aktualisiert", "description": "Neue Beschreibung"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["slug"] == "updatable"

    def test_update_wiki_slug(self, api_env):
        tmp_path, admin_key, _, client = api_env
        _create_test_wiki(client, tmp_path, "old-slug")
        resp = client.put(
            "/LLMWikiNG/api/v1/wikis/old-slug",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"name": "Umbenannt", "slug": "new-slug"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["slug"] == "new-slug"
        # Altes Verzeichnis weg, neues da
        assert not (tmp_path / "wikis" / "old-slug").exists()
        assert (tmp_path / "wikis" / "new-slug").exists()

    def test_delete_wiki(self, api_env):
        tmp_path, admin_key, _, client = api_env
        _create_test_wiki(client, tmp_path, "deleteme")
        resp = client.delete(
            "/LLMWikiNG/api/v1/wikis/deleteme",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True
        assert not (tmp_path / "wikis" / "deleteme").exists()

    def test_delete_main_wiki_returns_400(self, api_env):
        tmp_path, admin_key, _, client = api_env
        resp = client.delete(
            "/LLMWikiNG/api/v1/wikis/main",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 400

    def test_delete_nonexistent_wiki_returns_404(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.delete(
            "/LLMWikiNG/api/v1/wikis/gibtsnicht",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 404


# C. PAGE MANAGEMENT (V1 API)


class TestPageManagement:
    """Tests für Seiten-Listing, Erstellung, Lesen, Export."""

    def test_list_pages(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "pages-wiki")
        # Seite erstellen
        wiki_dir = tmp_path / "wikis" / slug
        (wiki_dir / "test-seite.md").write_text(
            "---\ntype: Concept\ntitle: Test\n---\n# Test\nInhalt.",
            encoding="utf-8",
        )
        resp = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["wiki"] == slug
        assert isinstance(data["pages"], list)
        # Index ist eine System-Seite -> wird möglicherweise gefiltert
        page_slugs = [p["slug"] for p in data["pages"]]
        assert "test-seite" in page_slugs

    def test_create_page_via_api(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "create-page")
        resp = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={
                "slug": "neue-seite",
                "content": "---\ntype: Concept\ntitle: Neue Seite\n---\n# Neue Seite\nHallo Welt.",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["slug"] == "neue-seite"
        # Datei muss existieren
        assert (tmp_path / "wikis" / slug / "neue-seite.md").exists()

    def test_api_update_preserves_unknown_okf_extension_fields(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "extension-page")
        page_path = tmp_path / "wikis" / slug / "extension-page.md"
        page_path.write_text(
            "---\ntype: Reference\nx-owner: platform\n---\n# Original\n",
            encoding="utf-8",
        )

        response = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"slug": "extension-page", "content": "# Updated\n"},
        )

        assert response.status_code == 200
        from services.okf import load_okf_frontmatter
        updated = load_okf_frontmatter(page_path.read_text(encoding="utf-8"))
        assert updated.metadata["x-owner"] == "platform"
        assert updated.content.startswith("# Updated")

    def test_create_page_rejects_close_duplicate(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "duplicate-page")
        wiki_dir = tmp_path / "wikis" / slug
        (wiki_dir / "existing.md").write_text(
            "---\ntype: Concept\ntitle: Search Index\n---\n# Search Index\n\nMatrix search index stores documents.",
            encoding="utf-8",
        )
        response = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"slug": "copy", "content": "# Search Index\n\nMatrix search index stores documents."},
        )
        assert response.status_code == 409
        assert response.json()["detail"]["matches"][0]["slug"] == "existing"

    def test_create_page_gets_frontmatter(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "fm-wiki")
        resp = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"slug": "auto-fm", "content": "# Ohne Frontmatter\nNur Text."},
        )
        assert resp.status_code == 200
        # ensure_okf_frontmatter sollte Frontmatter ergänzt haben
        content = (tmp_path / "wikis" / slug / "auto-fm.md").read_text(encoding="utf-8")
        assert content.startswith("---")

    def test_read_page_via_api(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "read-wiki")
        wiki_dir = tmp_path / "wikis" / slug
        (wiki_dir / "lesen.md").write_text(
            "---\ntype: Concept\ntitle: Lese mich\n---\n# Lese mich\nInhalt hier.",
            encoding="utf-8",
        )
        resp = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages/lesen",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "content" in data
        assert "Lese mich" in data["content"]
        assert data["frontmatter"]["type"] == "Concept"
        assert data["okf_assessment"]["trust_tier"] == "unverified"
        assert data["okf_assessment"]["status"] == "stable"

        usage = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/usage",
            headers={"X-API-Key": admin_key},
        )
        assert usage.status_code == 200
        assert usage.json()["total_reads"] >= 1

    def test_api_flags_a_page_when_same_source_has_a_newer_recorded_date(self, api_env):
        from services.cache import invalidate_wiki_cache
        from services.sources import ensure_source_attribution

        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "source-version-wiki")
        wiki_dir = tmp_path / "wikis" / slug
        source = "https://example.org/policy"
        for page_slug, answer, last_modified in (
            ("policy-v1", "17 days", "2026-11-30T10:00:00Z"),
            ("policy-v2", "42 days", "2026-12-08T10:00:00Z"),
        ):
            content = ensure_source_attribution(
                f"---\ntype: Reference\ntitle: Policy {page_slug}\n---\n\n# Policy\n\nThe answer is {answer}.\n",
                [{"id": "policy", "resource": source, "title": "Policy", "last_modified": last_modified}],
            )
            (wiki_dir / f"{page_slug}.md").write_text(content, encoding="utf-8")
        invalidate_wiki_cache(slug)

        response = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages/policy-v1",
            headers={"X-API-Key": admin_key},
        )

        assert response.status_code == 200
        warning = response.json()["okf_assessment"]["outdated_sources"][0]
        assert warning["cited_last_modified"] == "2026-11-30T10:00:00Z"
        assert warning["latest_last_modified"] == "2026-12-08T10:00:00Z"
        assert warning["latest_page_slug"] == "policy-v2"

    def test_read_nonexistent_page_returns_404(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "404-wiki")
        resp = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages/doesnotexist",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 404

    def test_export_page_via_api(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "export-wiki")
        wiki_dir = tmp_path / "wikis" / slug
        (wiki_dir / "export-me.md").write_text(
            "---\ntype: Concept\ntitle: Export\n---\n# Export\nInhalt.",
            encoding="utf-8",
        )
        resp = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages/export-me/export",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert "exported_to" in data

    def test_system_page_cannot_be_overwritten(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "sys-wiki")
        resp = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"slug": "index", "content": "Überschreiben!"},
        )
        assert resp.status_code == 400

    def test_pages_in_nonexistent_wiki_returns_404(self, api_env):
        tmp_path, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/wikis/niemals/pages",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 404
        assert not (tmp_path / "wikis" / "niemals").exists()


# D. DIRECT INGEST API (Wiki-spezifisch)


class TestDirectIngest:
    """Tests für POST /wiki/{wiki_name}/api/ingest (Datei, URL, Text).

    Da die ingest-Endpunkte ./wiki.sh als Subprocess aufrufen (das im
    Testmodus nicht existiert), mocken wir subprocess.run.
    """

    @staticmethod
    def _mock_subprocess(monkeypatch):
        """Mockt subprocess.run so dass Ingest-Tests ohne wiki.sh funktionieren."""
        import subprocess

        def fake_run(cmd, **kwargs):
            """Simuliert wiki.sh ingest: Kopiert die Quelldatei ins Wiki-Verzeichnis."""
            from types import SimpleNamespace
            # cmd = ["./wiki.sh", "ingest", "/pfad/zu/datei.md", optional "--title", "Titel"]
            if "ingest" in cmd and len(cmd) >= 3:
                src = Path(cmd[2])
                if src.exists():
                    # WIKI_DIR aus env holen
                    wiki_dir = Path(kwargs.get("env", {}).get("WIKI_DIR", "."))
                    wiki_dir.mkdir(parents=True, exist_ok=True)
                    # Slug aus Dateiname
                    slug = src.stem
                    dest = wiki_dir / f"{slug}.md"
                    content = src.read_text(encoding="utf-8")
                    # Title aus --title Argument
                    if "--title" in cmd:
                        idx = cmd.index("--title")
                        title = cmd[idx + 1] if idx + 1 < len(cmd) else slug
                    else:
                        title = slug
                    # OKF-Frontmatter hinzufügen falls fehlt
                    if not content.startswith("---"):
                        content = f"---\ntype: Concept\ntitle: \"{title}\"\n---\n{content}"
                    dest.write_text(content, encoding="utf-8")
                    return SimpleNamespace(returncode=0, stderr="", stdout="")
                return SimpleNamespace(returncode=1, stderr="Quelldatei nicht gefunden", stdout="")
            return SimpleNamespace(returncode=1, stderr="Unbekannter Befehl", stdout="")

        monkeypatch.setattr(subprocess, "run", fake_run)

    def test_text_ingest(self, api_env, monkeypatch):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "ingest-text")
        self._mock_subprocess(monkeypatch)
        resp = client.post(
            f"/LLMWikiNG/wiki/{slug}/api/ingest",
            headers={"X-API-Key": admin_key},
            data={"text": "Dies ist ein Testinhalt für den Ingest.", "title": "Text-Ingest-Test"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["wiki"] == slug
        assert len(data["processed"]) > 0
        assert len(data["errors"]) == 0

    def test_text_ingest_adds_heading(self, api_env, monkeypatch):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "ingest-heading")
        self._mock_subprocess(monkeypatch)
        resp = client.post(
            f"/LLMWikiNG/wiki/{slug}/api/ingest",
            headers={"X-API-Key": admin_key},
            data={"text": "Nur Fließtext ohne Überschrift.", "title": "Mit Titel"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_file_ingest(self, api_env, monkeypatch):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "ingest-file")
        self._mock_subprocess(monkeypatch)
        md_content = "---\ntype: Concept\ntitle: Datei-Test\n---\n# Datei-Test\nDateiinhalte."
        file_data = io.BytesIO(md_content.encode("utf-8"))
        resp = client.post(
            f"/LLMWikiNG/wiki/{slug}/api/ingest",
            headers={"X-API-Key": admin_key},
            files={"file": ("test-upload.md", file_data, "text/markdown")},
            data={"title": "Datei-Upload-Test"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert len(data["processed"]) > 0

    def test_frontend_file_ingest(self, api_env, monkeypatch):
        tmp_path, _, _, client = api_env
        import core.storage as storage
        from core.security import create_session
        admin = next(user for user in storage.list_users() if user["role"] == "admin")
        client.cookies.set("session", create_session(admin["id"]))
        slug = _create_test_wiki(client, tmp_path, "ingest-frontend-file")
        self._mock_subprocess(monkeypatch)
        md_content = "Frontend Upload Content"
        file_data = io.BytesIO(md_content.encode("utf-8"))
        resp = client.post(
            "/LLMWikiNG/ingest",
            data={"type": "file", "wiki": slug},
            files={"file": ("frontend-upload.md", file_data, "text/markdown")},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert "Fehler beim Ingest" not in resp.text
        ingested = tmp_path / "wikis" / slug / "frontend-upload.md"
        assert ingested.is_file(), resp.text
        assert "Frontend Upload Content" in ingested.read_text(encoding="utf-8")

    def test_frontend_url_ingest_preserves_original_and_archive_sources(self, api_env, monkeypatch):
        tmp_path, _, _, client = api_env
        import core.storage as storage
        from core.security import create_session
        from types import SimpleNamespace
        admin = next(user for user in storage.list_users() if user["role"] == "admin")
        client.cookies.set("session", create_session(admin["id"]))
        slug = _create_test_wiki(client, tmp_path, "ingest-frontend-web")
        monkeypatch.setattr("services.sources.fetch_webpage", lambda url: {
            "url": "https://example.org/final", "title": "Web Article",
            "content": "Readable article text", "raw_bytes": b"<html><p>Readable article text</p></html>",
            "content_type": "text/html",
        })
        async def fake_ingest(filepath, **kwargs):
            dest = tmp_path / "wikis" / slug / "web-article.md"
            from services.sources import ensure_source_attribution
            env = kwargs["env"]
            content = filepath.read_text(encoding="utf-8")
            assert env["LLM_BACKEND"] == "none"
            content = ensure_source_attribution(content, __import__("json").loads(env["INGEST_SOURCES_JSON"]))
            dest.write_text(content, encoding="utf-8")
            return SimpleNamespace(returncode=0, stderr="")
        monkeypatch.setattr("api.routes.pages.run_ingest_async", fake_ingest)
        response = client.post("/LLMWikiNG/ingest", data={
            "type": "url", "wiki": slug, "url": "https://example.org/start",
        }, follow_redirects=True)
        assert response.status_code == 200
        article = tmp_path / "wikis" / slug / "web-article.md"
        assert article.is_file(), response.text
        body = article.read_text(encoding="utf-8")
        assert "https://example.org/start" in body
        assert "https://example.org/final" in body
        assert "/raw/" in body
        assert body.count("## Sources") == 1

    def test_api_url_ingest_works_without_llm_and_preserves_sources(self, api_env, monkeypatch):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "ingest-api-web")
        monkeypatch.setattr("services.sources.fetch_webpage", lambda url: {
            "url": "https://example.org/article", "title": "API Article",
            "content": "Readable API page", "raw_bytes": b"<p>Readable API page</p>",
            "content_type": "text/html",
        })
        async def fake_ingest(filepath, **kwargs):
            from services.sources import ensure_source_attribution
            env = kwargs["env"]
            assert env["LLM_BACKEND"] == "none"
            content = ensure_source_attribution(
                filepath.read_text(encoding="utf-8"),
                __import__("json").loads(env["INGEST_SOURCES_JSON"]),
            )
            (tmp_path / "wikis" / slug / "api-article.md").write_text(content, encoding="utf-8")
            return SimpleNamespace(returncode=0, stderr="")
        from types import SimpleNamespace
        monkeypatch.setattr("api.routes.api.run_ingest_async", fake_ingest)
        response = client.post(
            f"/LLMWikiNG/wiki/{slug}/api/ingest",
            headers={"X-API-Key": admin_key},
            data={"url": "https://example.org/start"},
        )
        assert response.status_code == 200
        assert response.json()["processed"] == ["https://example.org/start"]
        page = (tmp_path / "wikis" / slug / "api-article.md").read_text(encoding="utf-8")
        assert "https://example.org/start" in page
        assert "https://example.org/article" in page
        assert page.count("## Sources") == 1

    def test_ingest_nonexistent_wiki_returns_404(self, api_env, monkeypatch):
        tmp_path, admin_key, _, client = api_env
        self._mock_subprocess(monkeypatch)
        resp = client.post(
            "/LLMWikiNG/wiki/niemals/api/ingest",
            headers={"X-API-Key": admin_key},
            data={"text": "Test"},
        )
        assert resp.status_code == 404
        assert not (tmp_path / "wikis" / "niemals").exists()

    def test_ingest_without_content(self, api_env, monkeypatch):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "ingest-empty")
        self._mock_subprocess(monkeypatch)
        resp = client.post(
            f"/LLMWikiNG/wiki/{slug}/api/ingest",
            headers={"X-API-Key": admin_key},
            data={},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert len(data["processed"]) == 0

    def test_ingest_returns_view_urls(self, api_env, monkeypatch):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "ingest-url")
        self._mock_subprocess(monkeypatch)
        resp = client.post(
            f"/LLMWikiNG/wiki/{slug}/api/ingest",
            headers={"X-API-Key": admin_key},
            data={"text": "Ein Test.", "title": "URL-Test"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "view_urls" in data
        if data["processed"]:
            assert len(data["view_urls"]) > 0
            assert slug in data["view_urls"][0]


# E. SYNC API


class TestSync:
    """Tests für POST /wiki/{wiki_name}/api/sync."""

    def test_sync_wiki(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "sync-wiki")
        resp = client.post(
            f"/LLMWikiNG/wiki/{slug}/api/sync",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["wiki"] == slug


# F. SEARCH API


class TestSearchApi:
    """Tests für GET /api/v1/search?q=...&wiki=..."""

    def test_search_empty_query(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/search?q=&wiki=main",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["results"] == []

    def test_search_with_query(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "search-wiki")
        wiki_dir = tmp_path / "wikis" / slug
        (wiki_dir / "python.md").write_text(
            "---\ntype: Concept\ntitle: Python\n---\n# Python\nEine Programmiersprache.",
            encoding="utf-8",
        )
        resp = client.get(
            f"/LLMWikiNG/api/v1/search?q=Python&wiki={slug}",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "results" in data
        assert isinstance(data["results"], list)

    def test_search_cross_wiki(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "xwiki")
        wiki_dir = tmp_path / "wikis" / slug
        (wiki_dir / "rust.md").write_text(
            "---\ntype: Concept\ntitle: Rust\n---\n# Rust\nSystemprogrammierung.",
            encoding="utf-8",
        )
        resp = client.get(
            "/LLMWikiNG/api/v1/search?q=Rust&wiki=all",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data["results"], list)


# G. GRAPH API


class TestGraphApi:
    """Tests für Graph-Endpunkte."""

    def test_graph_full(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "graph-wiki")
        wiki_dir = tmp_path / "wikis" / slug
        (wiki_dir / "seite-a.md").write_text(
            "---\ntype: Concept\ntitle: A\n---\n# A\n[B](./seite-b.md)",
            encoding="utf-8",
        )
        (wiki_dir / "seite-b.md").write_text(
            "---\ntype: Concept\ntitle: B\n---\n# B\nKeine Links.",
            encoding="utf-8",
        )
        resp = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/graph",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "nodes" in data or "items" in data or isinstance(data, dict)

    def test_graph_paginated(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "graph-pag")
        wiki_dir = tmp_path / "wikis" / slug
        (wiki_dir / "p1.md").write_text(
            "---\ntype: Concept\ntitle: P1\n---\n# P1",
            encoding="utf-8",
        )
        resp = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/graph/paginated?page=0&page_size=10",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200

    def test_graph_tda(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "graph-tda")
        (tmp_path / "wikis" / slug / "note.md").write_text(
            "---\ntype: Concept\ntitle: Note\n---\n# Note\n", encoding="utf-8"
        )
        resp = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/graph/tda",
            headers={"X-API-Key": admin_key},
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["betti_0"] == 1
        assert data["betti_1_graph"] == 0
        assert data["betti_1_clique"] == 0


# H. STATS & LINT API


class TestStatsLintApi:
    """Tests für Stats- und Lint-Endpunkte."""

    def test_wiki_stats(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "stats-wiki")
        resp = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/stats",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["wiki"] == slug

    def test_wiki_lint(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "lint-wiki")
        resp = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/lint",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        # Lint-Ergebnis Should have expected fields
        assert isinstance(data, dict)

    def test_scheduled_maintenance_audit_endpoint(self, api_env, monkeypatch):
        _, admin_key, _, client = api_env
        monkeypatch.setattr(
            "services.maintenance_audit.get_latest_maintenance_audit",
            lambda wiki=None: {"status": "complete", "wikis": [{"wiki": wiki or "main"}]},
        )
        response = client.get(
            "/LLMWikiNG/api/v1/maintenance/audit?wiki=main",
            headers={"X-API-Key": admin_key},
        )
        assert response.status_code == 200
        assert response.json()["wikis"][0]["wiki"] == "main"


# I. USER MANAGEMENT (Admin-only)


class TestUserManagement:
    """Tests für User-CRUD über die API."""

    def test_list_users(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/users",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "users" in data
        assert len(data["users"]) >= 1  # mindestens admin

    def test_create_user(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.post(
            "/LLMWikiNG/api/v1/users",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"username": "newuser", "password": "Passw0rd!", "role": "editor"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["ok"] is True
        assert data["username"] == "newuser"

    def test_create_user_duplicate_returns_409(self, api_env):
        _, admin_key, _, client = api_env
        # admin existiert bereits
        resp = client.post(
            "/LLMWikiNG/api/v1/users",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"username": "admin", "password": "Passw0rd!"},
        )
        assert resp.status_code == 409

    def test_create_user_missing_fields_returns_400(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.post(
            "/LLMWikiNG/api/v1/users",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"username": ""},
        )
        assert resp.status_code == 400

    def test_delete_user(self, api_env):
        _, admin_key, _, client = api_env
        # Erst User erstellen
        resp = client.post(
            "/LLMWikiNG/api/v1/users",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"username": "to_delete", "password": "Passw0rd!"},
        )
        assert resp.status_code == 201
        # User-ID holen
        resp2 = client.get(
            "/LLMWikiNG/api/v1/users",
            headers={"X-API-Key": admin_key},
        )
        users = resp2.json()["users"]
        target = next(u for u in users if u["username"] == "to_delete")
        resp3 = client.delete(
            f"/LLMWikiNG/api/v1/users/{target['id']}",
            headers={"X-API-Key": admin_key},
        )
        assert resp3.status_code == 200

    def test_editor_cannot_create_user(self, api_env):
        _, _, editor_key, client = api_env
        resp = client.post(
            "/LLMWikiNG/api/v1/users",
            headers={"X-API-Key": editor_key, "Content-Type": "application/json"},
            json={"username": "fail", "password": "x"},
        )
        assert resp.status_code == 403


# J. API KEY MANAGEMENT (Admin-only)


class TestApiKeyManagement:
    """Tests für API-Key-CRUD über die API."""

    def test_list_api_keys(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/api-keys",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "api_keys" in data

    def test_create_api_key(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.post(
            "/LLMWikiNG/api/v1/api-keys",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"name": "Test-Key-Neu", "require_password": False, "scopes": ["read"]},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["ok"] is True
        assert "api_key" in data
        # Key muss mit llmw_ anfangen
        assert data["api_key"].startswith("llmw_")

    def test_delete_api_key(self, api_env):
        tmp_path, admin_key, _, client = api_env
        # Key erstellen
        resp = client.post(
            "/LLMWikiNG/api/v1/api-keys",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"name": "Zum-Löschen", "require_password": False},
        )
        key_id = resp.json()["id"]
        # Löschen
        resp2 = client.delete(
            f"/LLMWikiNG/api/v1/api-keys/{key_id}",
            headers={"X-API-Key": admin_key},
        )
        assert resp2.status_code == 200

    def test_editor_cannot_create_key(self, api_env):
        _, _, editor_key, client = api_env
        resp = client.post(
            "/LLMWikiNG/api/v1/api-keys",
            headers={"X-API-Key": editor_key, "Content-Type": "application/json"},
            json={"name": "Fail"},
        )
        assert resp.status_code == 403


# K. SYSTEM STATUS & AUDIT


class TestSystemApi:
    """Tests für System-Endpunkte (Status, Audit, Cache)."""

    def test_api_status(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/status",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "authenticated_user" in data

    def test_system_status(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/system/status",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "version" in data
        assert "wikis" in data

    def test_system_health_uses_cached_okf_concept_snapshot(self, api_env, monkeypatch):
        from services import status

        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "health-wiki")
        concept_path = tmp_path / "wikis" / slug / "concept.md"
        concept_path.write_text(
            "---\ntype: Concept\ntitle: Health concept\ntags: [health]\n---\n# Health\n",
            encoding="utf-8",
        )
        status._health_snapshots.clear()
        lint_calls = []
        monkeypatch.setattr(status, "run_lint", lambda wiki, **kwargs: lint_calls.append(wiki) or {
            "concept_count": 1,
            "issue_count": 0,
            "okf_format_issues": [],
            "missing_type": [],
            "changed_sources": [],
            "missing": [],
            "broken_links": [],
        })
        monkeypatch.setattr(status, "is_sync_needed", lambda wiki: False)

        endpoint = "/LLMWikiNG/api/v1/system/health"
        first = client.get(endpoint, headers={"X-API-Key": admin_key})
        second = client.get(endpoint, headers={"X-API-Key": admin_key})

        assert first.status_code == second.status_code == 200
        wiki_health = next(item for item in first.json()["wikis"] if item["slug"] == slug)
        assert wiki_health["page_count"] == 1
        assert wiki_health["readiness"]["ready"] is True
        assert lint_calls == [slug]

    def test_audit_logs(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/system/audit?limit=10",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "logs" in data
        assert "total" in data

    def test_audit_logs_with_filter(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/system/audit?action=login&limit=5",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200

    def test_cache_stats(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/cache/stats",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200

    def test_cache_clear(self, api_env):
        _, admin_key, _, client = api_env
        resp = client.post(
            "/LLMWikiNG/api/v1/cache/clear",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

    def test_system_sync(self, api_env):
        tmp_path, admin_key, _, client = api_env
        _create_test_wiki(client, tmp_path, "sync-all")
        resp = client.post(
            "/LLMWikiNG/api/v1/system/sync",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "results" in data


# K. SYSTEM UPDATE API


class TestSystemUpdateApi:
    """Tests für System-Update-API-Endpunkte (check + run)."""

    def test_update_check_returns_version_info(self, api_env, monkeypatch):
        """GET /system/update/check liefert Versionen und Status."""
        _, admin_key, _, client = api_env

        def mock_run(cmd, **kwargs):
            class FakeProc:
                returncode = 0
                stdout = "2.11.0"
                stderr = ""
            return FakeProc()

        monkeypatch.setattr("subprocess.run", mock_run)

        resp = client.get(
            "/LLMWikiNG/api/v1/system/update/check",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert "local_version" in data
        assert "remote_version" in data
        assert "update_available" in data
        assert "up_to_date" in data
        assert isinstance(data["update_available"], bool)
        assert isinstance(data["up_to_date"], bool)

    def test_update_check_requires_admin(self, api_env):
        """Nur Admins dürfen Update-Check ausführen."""
        _, _, editor_key, client = api_env
        resp = client.get(
            "/LLMWikiNG/api/v1/system/update/check",
            headers={"X-API-Key": editor_key},
        )
        assert resp.status_code == 403

    def test_update_check_no_key_returns_401(self, api_env):
        """Ohne API-Key wird 401 zurückgegeben."""
        _, _, _, client = api_env
        resp = client.get("/LLMWikiNG/api/v1/system/update/check")
        assert resp.status_code == 401

    def test_update_run_executes_update(self, api_env, monkeypatch, tmp_path):
        """POST /system/update/run führt das Update-Skript aus."""
        _, admin_key, _, client = api_env

        # update.sh muss im PROJECT_ROOT existieren – fake anlegen
        import core.config as cfg
        fake_script = cfg.PROJECT_ROOT / "update.sh"
        fake_script.write_text("#!/bin/bash\necho 'done'", encoding="utf-8")

        def mock_run(cmd, **kwargs):
            class FakeProc:
                returncode = 0
                stdout = "===========================================================\n"
                stdout += "           Update abgeschlossen!\n"
                stdout += "===========================================================\n"
                stdout += "  2.10.0 -> 2.11.0\n"
                stderr = ""
            return FakeProc()

        monkeypatch.setattr("subprocess.run", mock_run)

        resp = client.post(
            "/LLMWikiNG/api/v1/system/update/run",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert "old_version" in data
        assert "new_version" in data
        assert "output" in data

    def test_update_run_requires_admin(self, api_env, monkeypatch):
        """Nur Admins dürfen Updates ausführen."""
        _, _, editor_key, client = api_env
        resp = client.post(
            "/LLMWikiNG/api/v1/system/update/run",
            headers={"X-API-Key": editor_key},
        )
        assert resp.status_code == 403

    def test_update_run_reports_script_failure(self, api_env, monkeypatch):
        """A failing updater must not be reported as a successful API update."""
        _, admin_key, _, client = api_env

        import core.config as cfg
        fake_script = cfg.PROJECT_ROOT / "update.sh"
        fake_script.write_text("#!/bin/bash\nexit 23", encoding="utf-8")

        def mock_run(cmd, **kwargs):
            class FakeProc:
                returncode = 23
                stdout = "Dependencies could not be installed.\n"
                stderr = ""
            return FakeProc()

        monkeypatch.setattr("subprocess.run", mock_run)

        resp = client.post(
            "/LLMWikiNG/api/v1/system/update/run",
            headers={"X-API-Key": admin_key},
        )

        assert resp.status_code == 502
        detail = resp.json()["detail"]
        assert detail["message"] == "Update-Skript fehlgeschlagen."
        assert detail["exit_code"] == 23
        assert detail["updated"] is False
        assert "Dependencies could not be installed" in detail["output"]

    def test_update_run_no_key_returns_401(self, api_env):
        """Ohne API-Key wird 401 zurückgegeben."""
        _, _, _, client = api_env
        resp = client.post("/LLMWikiNG/api/v1/system/update/run")
        assert resp.status_code == 401

    def test_update_run_timeout(self, api_env, monkeypatch):
        """Timeout bei Update-Skript liefert 504."""
        _, admin_key, _, client = api_env

        # update.sh muss existieren
        import core.config as cfg
        fake_script = cfg.PROJECT_ROOT / "update.sh"
        fake_script.write_text("#!/bin/bash\necho 'done'", encoding="utf-8")

        def mock_run_timeout(cmd, **kwargs):
            import subprocess as _sp
            raise _sp.TimeoutExpired(cmd, timeout=300)

        monkeypatch.setattr("subprocess.run", mock_run_timeout)

        resp = client.post(
            "/LLMWikiNG/api/v1/system/update/run",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 504

    def test_update_check_error_fetching(self, api_env, monkeypatch):
        """502 wenn Git-Remote-Version nicht abrufbar ist."""
        _, admin_key, _, client = api_env

        def mock_run_fail(cmd, **kwargs):
            class FakeProc:
                returncode = 1
                stdout = ""
                stderr = "fatal: remote error"
            return FakeProc()

        monkeypatch.setattr("subprocess.run", mock_run_fail)

        resp = client.get(
            "/LLMWikiNG/api/v1/system/update/check",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 502


# L. RAW INGEST & PENDING (V1 API)


class TestRawIngest:
    """Tests für Roh-Upload und Pending-Ingest."""

    def test_upload_raw_file(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "raw-up")
        file_data = io.BytesIO(b"Dies ist ein Rohdokument.")
        resp = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/ingest",
            headers={"X-API-Key": admin_key},
            files={"file": ("raw-doc.txt", file_data, "text/plain")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert len(data["saved"]) > 0
        pending = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pending",
            headers={"X-API-Key": admin_key},
        ).json()["pending"]
        assert len(pending) == 1
        assert pending[0]["source_name"] == "raw-doc.txt"
        assert pending[0]["wiki"] == slug

    def test_pending_uploads_stay_with_their_wiki_and_keep_provenance(self, api_env, monkeypatch):
        tmp_path, admin_key, _, client = api_env
        wiki_a = _create_test_wiki(client, tmp_path, "queue-alpha")
        wiki_b = _create_test_wiki(client, tmp_path, "queue-beta")
        for wiki, name in ((wiki_a, "same.txt"), (wiki_b, "same.txt")):
            response = client.post(
                f"/LLMWikiNG/api/v1/wikis/{wiki}/ingest",
                headers={"X-API-Key": admin_key},
                files={"file": (name, io.BytesIO(f"Source for {wiki}".encode()), "text/plain")},
            )
            assert response.status_code == 200

        pending_a = client.get(
            f"/LLMWikiNG/api/v1/wikis/{wiki_a}/pending", headers={"X-API-Key": admin_key},
        ).json()["pending"]
        pending_b = client.get(
            f"/LLMWikiNG/api/v1/wikis/{wiki_b}/pending", headers={"X-API-Key": admin_key},
        ).json()["pending"]
        assert len(pending_a) == len(pending_b) == 1
        assert pending_a[0]["name"] != pending_b[0]["name"]

        async def fake_ingest(filepath, **kwargs):
            from services.sources import ensure_source_attribution
            env = kwargs["env"]
            assert env["INGEST_SOURCE_TITLE"] == "same.txt"
            page = tmp_path / "wikis" / wiki_a / "from-pending.md"
            page.write_text(ensure_source_attribution(
                "---\ntype: Concept\ntitle: Pending\n---\n\n# Pending\n\nSummary.\n",
                [{"title": env["INGEST_SOURCE_TITLE"], "resource": env["INGEST_SOURCE_RESOURCE"]}],
            ), encoding="utf-8")
            return SimpleNamespace(returncode=0, stderr="")

        from types import SimpleNamespace
        monkeypatch.setattr("api.routes.api.run_ingest_async", fake_ingest)
        result = client.post(
            f"/LLMWikiNG/api/v1/wikis/{wiki_a}/ingest/process",
            headers={"X-API-Key": admin_key},
        )
        assert result.status_code == 200
        assert result.json()["processed"] == [pending_a[0]["name"]]
        page = (tmp_path / "wikis" / wiki_a / "from-pending.md").read_text(encoding="utf-8")
        assert "## Sources" in page and "/raw/queue-alpha/" in page
        still_pending_b = client.get(
            f"/LLMWikiNG/api/v1/wikis/{wiki_b}/pending", headers={"X-API-Key": admin_key},
        ).json()["pending"]
        assert [item["name"] for item in still_pending_b] == [pending_b[0]["name"]]

    def test_matrix_ingest_requires_and_indexes_source_footer(self, api_env, monkeypatch):
        _, admin_key, _, client = api_env
        captured = {}
        class FakeIndexer:
            async def index_document_async(self, **kwargs):
                captured.update(kwargs)
                return True
        monkeypatch.setattr("api.routes.matrix._get_indexer", lambda request: FakeIndexer())
        endpoint = "/LLMWikiNG/api/v1/matrix/ingest"
        headers = {"X-API-Key": admin_key}
        payload = {"doc_id": "matrix-source-test", "content": "# Source test\n\nBody."}
        missing = client.post(endpoint, headers=headers, json=payload)
        assert missing.status_code == 400
        payload["sources"] = [{"title": "Original document", "resource": "https://example.org/source"}]
        saved = client.post(endpoint, headers=headers, json=payload)
        assert saved.status_code == 202
        assert "## Sources" in captured["content"]
        assert "https://example.org/source" in captured["content"]

    def test_pending_webui_shows_target_wiki_and_original_filename(self, api_env):
        tmp_path, admin_key, _, client = api_env
        import core.storage as storage
        from core.security import create_session
        admin = next(user for user in storage.list_users() if user["role"] == "admin")
        client.cookies.set("session", create_session(admin["id"]))
        slug = _create_test_wiki(client, tmp_path, "pending-ui-wiki")
        uploaded = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/ingest",
            headers={"X-API-Key": admin_key},
            files={"file": ("human-name.html", io.BytesIO(b"<p>Text</p>"), "text/html")},
        )
        assert uploaded.status_code == 200
        page = client.get("/LLMWikiNG/pending")
        assert page.status_code == 200
        assert "human-name.html" in page.text
        assert slug in page.text

    def test_list_pending(self, api_env):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "pend-wiki")
        resp = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pending",
            headers={"X-API-Key": admin_key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "pending" in data
        assert isinstance(data["pending"], list)


class TestAuditApi:
    """Tests für Audit Logging und Audit-Export Endpunkte."""

    def test_audit_logs_query(self, api_env):
        tmp_path, admin_key, _, client = api_env
        resp = client.get("/LLMWikiNG/api/v1/system/audit", headers={"X-API-Key": admin_key})
        assert resp.status_code == 200
        data = resp.json()
        assert "logs" in data
        assert "total" in data

    def test_audit_export_json_and_csv(self, client, auth_cookie):
        # Test JSON Export via web route
        client.cookies.update(auth_cookie)
        resp_json = client.get("/LLMWikiNG/audit/export?fmt=json")
        assert resp_json.status_code == 200
        assert "attachment; filename=audit_logs.json" in resp_json.headers.get("content-disposition", "")
        assert "logs" in resp_json.json()

        # Test CSV Export via web route
        resp_csv = client.get("/LLMWikiNG/audit/export?fmt=csv")
        assert resp_csv.status_code == 200
        assert "attachment; filename=audit_logs.csv" in resp_csv.headers.get("content-disposition", "")
        assert "Timestamp" in resp_csv.text


def test_web_bundle_export_writes_complete_html_atomically(client, auth_cookie, tmp_project):
    client.cookies.update(auth_cookie)
    slug = _create_test_wiki(client, tmp_project, "bundle-export")
    wiki_dir = tmp_project / "wikis" / slug
    (wiki_dir / "first.md").write_text(
        "---\ntype: Concept\ntitle: First Page\n---\n# First Page\n\nBundle content.\n",
        encoding="utf-8",
    )

    response = client.get(f"/LLMWikiNG/wiki/{slug}/export/bundle", follow_redirects=False)
    assert response.status_code in (302, 303, 307)
    exported = tmp_project / "output_docs" / f"{slug}__bundle.html"
    html = exported.read_text(encoding="utf-8")
    assert "First Page" in html
    assert "Bundle content." in html
    assert html.endswith("</body>\n</html>")
    assert not list(exported.parent.glob(".bundle-*.tmp"))



class TestServerBackupApi:
    """Tests für die Server-Backup REST API Endpunkte."""

    def test_backup_api_lifecycle(self, api_env):
        tmp_path, admin_key, _, client = api_env
        headers = {"X-API-Key": admin_key}

        # 1. Backups auflisten
        resp = client.get("/LLMWikiNG/api/v1/system/backups", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "backups" in data

        # 2. Backup erstellen
        resp_create = client.post("/LLMWikiNG/api/v1/system/backups", headers=headers)
        assert resp_create.status_code == 200
        data_create = resp_create.json()
        assert data_create["ok"] is True
        filename = data_create["filename"]

        # 3. Vorhandene Backups prüfen
        resp_list = client.get("/LLMWikiNG/api/v1/system/backups", headers=headers)
        assert resp_list.status_code == 200
        filenames = [b["filename"] for b in resp_list.json()["backups"]]
        assert filename in filenames

        # 4. Backup wiederherstellen
        resp_restore = client.post(f"/LLMWikiNG/api/v1/system/backups/{filename}/restore", headers=headers)
        assert resp_restore.status_code == 200
        assert resp_restore.json()["ok"] is True
        import core.storage as storage
        restored_admin = next(user for user in storage.list_users() if user["username"] == "admin")
        assert restored_admin.get("password_hash")

        # 5. Backup löschen
        resp_del = client.delete(f"/LLMWikiNG/api/v1/system/backups/{filename}", headers=headers)
        assert resp_del.status_code == 200
        assert resp_del.json()["ok"] is True


# M. INTEGRATIONSTESTS (Ingest → Read → Search → Delete)


class TestFullIntegration:
    """Ende-zu-Ende-Tests: Kompletter Ingest-Read-Search-Lösch-Zyklus."""

    def test_ingest_read_search_delete_cycle(self, api_env, monkeypatch):
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "e2e-wiki")

        # Mock subprocess für wiki.sh ingest
        import subprocess
        from types import SimpleNamespace

        def fake_run(cmd, **kwargs):
            if "ingest" in cmd and len(cmd) >= 3:
                src = Path(cmd[2])
                if src.exists():
                    wiki_dir = Path(kwargs.get("env", {}).get("WIKI_DIR", "."))
                    wiki_dir.mkdir(parents=True, exist_ok=True)
                    slug_name = src.stem
                    dest = wiki_dir / f"{slug_name}.md"
                    content = src.read_text(encoding="utf-8")
                    if "--title" in cmd:
                        idx = cmd.index("--title")
                        title = cmd[idx + 1] if idx + 1 < len(cmd) else slug_name
                    else:
                        title = slug_name
                    if not content.startswith("---"):
                        content = f"---\ntype: Concept\ntitle: \"{title}\"\n---\n{content}"
                    dest.write_text(content, encoding="utf-8")
                    return SimpleNamespace(returncode=0, stderr="", stdout="")
                return SimpleNamespace(returncode=1, stderr="File not found", stdout="")
            return SimpleNamespace(returncode=1, stderr="Unknown", stdout="")

        monkeypatch.setattr(subprocess, "run", fake_run)

        # 1. Text ingestiern
        resp = client.post(
            f"/LLMWikiNG/wiki/{slug}/api/ingest",
            headers={"X-API-Key": admin_key},
            data={
                "text": "# Integration Test\nDies ist ein E2E-Test mit Python-Inhalten.",
                "title": "Integration Test",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True
        assert len(resp.json()["processed"]) > 0

        # Cache leeren damit neue Dateien sichtbar sind
        from services.cache import get_cache
        get_cache().clear()

        # 2. Wiki-Stats prüfen
        resp5 = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/stats",
            headers={"X-API-Key": admin_key},
        )
        assert resp5.status_code == 200

        # 3. Sync ausführen
        resp6 = client.post(
            f"/LLMWikiNG/wiki/{slug}/api/sync",
            headers={"X-API-Key": admin_key},
        )
        assert resp6.status_code == 200
        assert resp6.json()["ok"] is True

        # 4. Datei direkt im Wiki-Verzeichnis prüfen
        wiki_files = list((tmp_path / "wikis" / slug).glob("*.md"))
        assert len(wiki_files) >= 2  # index.md + paste_text.md

    def test_create_read_page_via_api(self, api_env):
        """Testet den vollständigen Page-Erstellungs- und Lesezyklus."""
        tmp_path, admin_key, _, client = api_env
        slug = _create_test_wiki(client, tmp_path, "page-cycle")

        # 1. Seite erstellen
        content = (
            "---\ntype: Concept\ntitle: Test-Seite\ntags: [test, api]\n---\n"
            "# Test-Seite\n\nInhalt der Test-Seite mit [Link](./anderer.md)."
        )
        resp = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"slug": "test-seite", "content": content},
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

        # 2. Seite lesen
        resp2 = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages/test-seite",
            headers={"X-API-Key": admin_key},
        )
        assert resp2.status_code == 200
        data = resp2.json()
        assert "Test-Seite" in data["content"]

        # 3. Seite exportieren
        resp3 = client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug}/pages/test-seite/export",
            headers={"X-API-Key": admin_key},
        )
        assert resp3.status_code == 200
        assert resp3.json()["ok"] is True

    def test_multi_wiki_isolation(self, api_env):
        """Stellt sicher, dass Wikis voneinander isoliert sind."""
        tmp_path, admin_key, _, client = api_env
        slug_a = _create_test_wiki(client, tmp_path, "wiki-a")
        slug_b = _create_test_wiki(client, tmp_path, "wiki-b")

        # Seite in Wiki A erstellen
        client.post(
            f"/LLMWikiNG/api/v1/wikis/{slug_a}/pages",
            headers={"X-API-Key": admin_key, "Content-Type": "application/json"},
            json={"slug": "nur-hier", "content": "---\ntype: Concept\ntitle: Nur Hier\n---\nNur in Wiki A."},
        )

        # Wiki A: Seite sollte vorhanden sein
        resp_a = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug_a}/pages/nur-hier",
            headers={"X-API-Key": admin_key},
        )
        assert resp_a.status_code == 200

        # Wiki B: Seite sollte NICHT vorhanden sein
        resp_b = client.get(
            f"/LLMWikiNG/api/v1/wikis/{slug_b}/pages/nur-hier",
            headers={"X-API-Key": admin_key},
        )
        assert resp_b.status_code == 404
