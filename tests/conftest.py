# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Test-Fixtures und Test-Hilfen.

Stellt gemeinsame Fixtures für alle Tests bereit, inkl.:
- Isoliertes temporäres Projektverzeichnis (kein Zugriff auf Echtdaten)
- Schnelle Test-Wikis mit Beispiel-Seiten
- API-Client für Integrationstests
"""

import json
import sys
import sysconfig
from collections.abc import Generator
from pathlib import Path

import pytest

# Backend-Pfad für Imports hinzufügen
BACKEND_DIR = str(Path(__file__).resolve().parent.parent / "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


def pytest_sessionfinish(session, exitstatus):
    """Fail a free-threaded test run if any native extension enabled the GIL."""
    if sysconfig.get_config_var("Py_GIL_DISABLED") == 1:
        gil_enabled = getattr(sys, "_is_gil_enabled", None)
        if gil_enabled is None or gil_enabled():
            session.exitstatus = 1
            terminal = session.config.pluginmanager.get_plugin("terminalreporter")
            if terminal:
                terminal.write_sep("!", "Free-threaded test runtime re-enabled the GIL")




@pytest.fixture(autouse=True)
def tmp_project(tmp_path_factory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Erstellt ein vollständig isoliertes temporäres Projektverzeichnis.

    Erstellt die gleiche Struktur wie das echte Projekt:
    - config.json
    - data/
    - wikis/main/
    - raw/
    - output_docs/
    - lang/
    - templates/
    """
    tmp_path = tmp_path_factory.mktemp("isolated_project")
    # Verzeichnisse erstellen
    wikis_root = tmp_path / "wikis"
    main_wiki = wikis_root / "main"
    data_dir = tmp_path / "data"
    raw_dir = tmp_path / "raw"
    export_dir = tmp_path / "output_docs"
    lang_dir = tmp_path / "lang"
    templates_dir = tmp_path / "templates"

    scratch_dir = tmp_path / "scratch"
    for d in [wikis_root, main_wiki, data_dir, raw_dir, export_dir, lang_dir, templates_dir, scratch_dir]:
        d.mkdir(parents=True, exist_ok=True)

    # Standard config.json
    config = {
        "language": "de",
        "theme": "dark",
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
        "smtp_user": "",
        "smtp_pass": "",
        "use_tls": True,
        "recipients": "",
        "registration_enabled": True,
        "audit_enabled": True,
        "audit_disabled_categories": [],
        "ollama_host": "http://localhost:11434",
        "ollama_model": "llama3.2:3b",
        "secret_key": "test_secret_for_testing_only_1234567890abcdef",
    }
    (tmp_path / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

    # Standard-Sprachdateien
    de_translations = {
        "_meta": {"name": "Deutsch"},
        "sidebar": {"home": "Startseite", "search": "Suche"},
        "index": {"welcome_heading": "Willkommen"},
    }
    (lang_dir / "de.json").write_text(json.dumps(de_translations, indent=2, ensure_ascii=False), encoding="utf-8")
    en_translations = {
        "_meta": {"name": "English"},
        "sidebar": {"home": "Home", "search": "Search"},
        "index": {"welcome_heading": "Welcome"},
    }
    (lang_dir / "en.json").write_text(json.dumps(en_translations, indent=2), encoding="utf-8")

    # Leere users.json / api_keys.json / wikis.json
    (data_dir / "users.json").write_text("[]", encoding="utf-8")
    (data_dir / "api_keys.json").write_text("[]", encoding="utf-8")
    (data_dir / "wikis.json").write_text("[]", encoding="utf-8")

    # core.config Pfade umleiten
    import core.config as cfg
    monkeypatch.setattr(cfg, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(cfg, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(cfg, "DATA_DIR", data_dir)
    monkeypatch.setattr(cfg, "WIKIS_ROOT", wikis_root)
    monkeypatch.setattr(cfg, "WIKI_DIR", main_wiki)
    monkeypatch.setattr(cfg, "RAW_DIR", raw_dir)
    monkeypatch.setattr(cfg, "EXPORT_DIR", export_dir)
    monkeypatch.setattr(cfg, "LANG_DIR", lang_dir)
    monkeypatch.setattr(cfg, "SCRATCH_DIR", tmp_path / "scratch")

    # Übersetzungs-Cache zurücksetzen
    monkeypatch.setattr(cfg, "_translations_cache", {})

    # Audit-DB-Pfad umleiten
    import services.audit as audit_mod
    monkeypatch.setattr(audit_mod, "AUDIT_DB", data_dir / "audit_log.db")

    # Sync-Status-Datei
    import services.sync as sync_mod
    monkeypatch.setattr(sync_mod, "SYNC_STATUS_FILE", data_dir / "sync_status.json")

    # storage-Pfade umleiten
    import core.storage as storage_mod
    monkeypatch.setattr(storage_mod, "USERS_FILE", data_dir / "users.json")
    monkeypatch.setattr(storage_mod, "KEYS_FILE", data_dir / "api_keys.json")
    monkeypatch.setattr(storage_mod, "MCP_KEYS_FILE", data_dir / "mcp_keys.json")
    matrix_root = data_dir / "matrix"
    monkeypatch.setattr(cfg, "MATRIX_DATA_ROOT", matrix_root)
    import services.matrix_indexer as indexer_mod
    import services.matrix_searcher as searcher_mod
    monkeypatch.setattr(indexer_mod, "MATRIX_DATA_ROOT", matrix_root)
    monkeypatch.setattr(indexer_mod, "WIKIS_ROOT", wikis_root)
    monkeypatch.setattr(searcher_mod, "MATRIX_DATA_ROOT", matrix_root)
    import api.routes.matrix as matrix_mod
    monkeypatch.setattr(matrix_mod, "WIKIS_ROOT", wikis_root)

    # ---------------------------------------------------------------
    # Service-Module patchen: Diese importieren Config-Werte bei
    # Modul-Load als lokale Bindungen (z.B. `from core.config import PROJECT_ROOT`).
    # Nur core.config zu patchen reicht NICHT – die lokalen Referenzen
    # in den Service-Modulen bleiben auf dem alten Wert.
    # ---------------------------------------------------------------

    # services.wiki: PROJECT_ROOT, WIKI_DIR, RAW_DIR
    import services.wiki as wiki_svc
    monkeypatch.setattr(wiki_svc, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(wiki_svc, "WIKI_DIR", main_wiki)
    monkeypatch.setattr(wiki_svc, "RAW_DIR", raw_dir)

    # services.search: RAW_DIR, EXPORT_DIR (PROJECT_ROOT/WIKI_DIR entfallen, Wiki-Ordner laufen über wiki_path)
    import services.search as search_svc
    monkeypatch.setattr(search_svc, "RAW_DIR", raw_dir)
    monkeypatch.setattr(search_svc, "EXPORT_DIR", export_dir)

    # services.sync: DATA_DIR (SYNC_STATUS_FILE bereits oben gepatcht; PROJECT_ROOT/WIKI_DIR entfallen)
    import services.sync as sync_svc
    monkeypatch.setattr(sync_svc, "DATA_DIR", data_dir)

    # services.backup: PROJECT_ROOT
    import services.backup as backup_svc
    monkeypatch.setattr(backup_svc, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(backup_svc, "BACKUP_DIR", tmp_path / "backups")
    import services.tags as tags_svc
    monkeypatch.setattr(tags_svc, "DATA_DIR", data_dir)
    monkeypatch.setattr(tags_svc, "TAGS_STORE_FILE", data_dir / "tags.json")
    import services.quality as quality_svc
    monkeypatch.setattr(quality_svc, "_USAGE_FILE", data_dir / "usage.json")
    import services.email_sender as email_svc
    monkeypatch.setattr(email_svc, "CONFIG_FILE", tmp_path / "config.json")
    import api.routes.pages as pages_mod
    for name, value in (("PROJECT_ROOT", tmp_path), ("RAW_DIR", raw_dir),
                        ("EXPORT_DIR", export_dir), ("SCRATCH_DIR", scratch_dir),
                        ("DATA_DIR", data_dir), ("CONFIG_FILE", tmp_path / "config.json")):
        monkeypatch.setattr(pages_mod, name, value)

    # services.graph: WIKI_DIR
    import services.graph as graph_svc
    monkeypatch.setattr(graph_svc, "WIKI_DIR", main_wiki)

    # services.lint: WIKI_DIR, RAW_DIR
    import services.lint as lint_svc
    monkeypatch.setattr(lint_svc, "WIKI_DIR", main_wiki)
    monkeypatch.setattr(lint_svc, "RAW_DIR", raw_dir)

    # services.analytics: WIKI_DIR
    import services.analytics as analytics_svc
    monkeypatch.setattr(analytics_svc, "WIKI_DIR", main_wiki)

    # api.routes.api: WIKIS_ROOT, RAW_DIR, EXPORT_DIR, PROJECT_ROOT, DATA_DIR, SCRATCH_DIR
    import api.routes.api as api_mod
    monkeypatch.setattr(api_mod, "WIKIS_ROOT", wikis_root)
    monkeypatch.setattr(api_mod, "RAW_DIR", raw_dir)
    monkeypatch.setattr(api_mod, "EXPORT_DIR", export_dir)
    monkeypatch.setattr(api_mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(api_mod, "DATA_DIR", data_dir)
    monkeypatch.setattr(api_mod, "SCRATCH_DIR", scratch_dir)

    # api.routes.mcp: RAW_DIR, EXPORT_DIR, PROJECT_ROOT, DATA_DIR, WIKIS_ROOT
    try:
        import api.routes.mcp as mcp_mod
        monkeypatch.setattr(mcp_mod, "RAW_DIR", raw_dir)
        monkeypatch.setattr(mcp_mod, "EXPORT_DIR", export_dir)
        monkeypatch.setattr(mcp_mod, "PROJECT_ROOT", tmp_path)
        monkeypatch.setattr(mcp_mod, "DATA_DIR", data_dir)
        monkeypatch.setattr(mcp_mod, "WIKIS_ROOT", wikis_root)
    except ImportError:
        pass

    # core.config: LLMWIKING_MCP_KEY (wird von Middleware zur Laufzeit gelesen)
    monkeypatch.setattr(cfg, "LLMWIKING_MCP_KEY", "test_mcp_key_2026")

    # audit: _db_initialized zuruecksetzen damit init_db() pro Test die DB neu erstellt
    import services.audit as audit_mod
    monkeypatch.setattr(audit_mod, "_db_initialized", False)

    # ---------------------------------------------------------------
    # web.py und main.py: Module-level Bindungen auf echten
    # PROJECT_ROOT. templates = Jinja2Templates(directory=...) und
    # STATIC_DIR = PROJECT_ROOT / "static" wurden beim Import der
    # Module mit dem realen Pfad erstellt und müssen ebenfalls
    # umgeleitet werden, damit TemplateNotFound-Fehler vermieden
    # werden.
    # ---------------------------------------------------------------
    import web as web_mod
    from fastapi.templating import Jinja2Templates
    _real_templates_dir = Path(__file__).resolve().parent.parent / "templates"
    monkeypatch.setattr(web_mod, "templates", Jinja2Templates(directory=str(_real_templates_dir)))

    import main as main_mod
    _real_static_dir = Path(__file__).resolve().parent.parent / "static"
    monkeypatch.setattr(main_mod, "STATIC_DIR", _real_static_dir)

    # Process-global caches must not leak data between isolated project roots.
    from services.cache import get_cache
    get_cache().clear()

    yield tmp_path

    # Finish synchronous background syncs while their data paths remain patched.
    import threading
    for thread in threading.enumerate():
        if thread.name.startswith("sync-") and thread is not threading.current_thread():
            thread.join(timeout=10)
            assert not thread.is_alive(), "Background sync outlived its isolated project"


@pytest.fixture()
def wiki_with_pages(tmp_project: Path) -> Path:
    """Erstellt ein Wiki mit mehreren Beispiel-Seiten für Tests."""
    wiki_root = tmp_project / "wikis" / "main"

    # index.md
    (wiki_root / "index.md").write_text(
        """---
type: System
title: "Index"
---
# Wiki-Index

Willkommen im Wiki.

## Inhalt
* [Python](./python.md)
* [Rust](./rust.md)
* [Fehlende Seite](./nonexistent.md)
""",
        encoding="utf-8",
    )

    # python.md
    (wiki_root / "python.md").write_text(
        """---
type: Concept
title: "Python Programmiersprache"
tags: [programmierung, sprache]
---
# Python Programmiersprache

Python ist eine interpreted Sprache.

* [Rust](./rust.md) ist ebenfalls toll.
* [Fehlende Seite](./nonexistent.md)
""",
        encoding="utf-8",
    )

    # rust.md
    (wiki_root / "rust.md").write_text(
        """---
type: Concept
title: "Rust Programmiersprache"
tags: [programmierung, system]
---
# Rust Programmiersprache

Rust ist eine Systemprogrammiersprache.

* [Python](./python.md) ist einfacher.
""",
        encoding="utf-8",
    )

    # trail.md
    (wiki_root / "trail.md").write_text(
        """---
type: Trail
title: "Lernpfad Programmierung"
---
# Lernpfad Programmierung

## Path

[Python](./python.md)
[Rust](./rust.md)
""",
        encoding="utf-8",
    )

    # log.md
    (wiki_root / "log.md").write_text(
        """# Wiki-Aktivitätslogbuch

## 2025-01-15
* **Creation**: Python - Erstellt
* **Update**: Rust - Aktualisiert - Details hier

## 2025-01-10
* **Creation**: Rust - Erstellt
""",
        encoding="utf-8",
    )

    # ingestlater.md (System-Seite)
    (wiki_root / "ingestlater.md").write_text(
        "# Ingest Later\n\n> Liste von URLs.\n\n## Gemerkte URLs\n\n",
        encoding="utf-8",
    )

    # simple.md – Seite ohne outgoing Links (für Dead-End-Tests)
    (wiki_root / "simple.md").write_text(
        """---
type: Concept
title: "Einfache Seite"
---
# Einfache Seite

Diese Seite hat keine outgoing Links.
""",
        encoding="utf-8",
    )

    return tmp_project


@pytest.fixture()
def raw_files(tmp_project: Path) -> Path:
    """Erstellt Test-Rohdateien im raw/ Verzeichnis."""
    raw_dir = tmp_project / "raw"
    (raw_dir / "test_doc.txt").write_text("Dies ist ein Testdokument mit Python Inhalten.", encoding="utf-8")
    (raw_dir / "another_file.md").write_text("# Another File\n\nInhalt mit Rust.", encoding="utf-8")
    return tmp_project


@pytest.fixture()
def sample_users(tmp_project: Path) -> Path:
    """Erstellt Beispiel-Benutzer für Tests."""
    import core.storage as storage
    storage.create_user("admin", "Admin123!@#", role="admin")
    storage.create_user("editor", "Editor123!@#", role="editor")
    return tmp_project


@pytest.fixture()
def sample_api_keys(tmp_project: Path, sample_users: Path) -> tuple[Path, dict]:
    """Erstellt Beispiel-API-Keys und gibt (tmp_project, {username: user_dict, raw_keys}) zurück."""
    import core.storage as storage
    users = storage.list_users()
    admin = next(u for u in users if u["role"] == "admin")
    _, raw_key = storage.create_key(admin["id"], "Test-Key", require_password=False)
    return tmp_project, {"admin": admin, "raw_key": raw_key}


@pytest.fixture()
def app(tmp_project: Path):
    """Erstellt die FastAPI-App mit Test-Konfiguration."""
    # Cache zurücksetzen
    from services.cache import get_cache
    get_cache().clear()

    from main import create_app
    return create_app()


@pytest.fixture()
def client(app):
    """Erstellt einen TestClient für HTTP-Integrationstests."""
    from fastapi.testclient import TestClient
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def auth_cookie(client, sample_users) -> str:
    """Loggt einen Admin ein und gibt das Session-Cookie zurück."""
    resp = client.post(
        "/LLMWikiNG/login",
        data={"username": "admin", "password": "Admin123!@#"},
        follow_redirects=False,
    )
    # Session-Cookie aus der Response extrahieren
    # httpx Headers.items() liefert (key, value) tuples
    cookies = {}
    for key, value in resp.headers.items():
        if key.lower() == "set-cookie" and "session=" in value:
            cookie_value = value.split("session=")[1].split(";")[0]
            cookies["session"] = cookie_value
    return cookies
