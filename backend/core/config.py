# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Zentrale Konfiguration, Pfade und Übersetzungssystem.

Port von llmWiki.py auf FastAPI. Diese Module stellt projektweite Konstanten,
das Laden der config.json, das Sprachensystem und die Übersetzungsfunktion
bereit, die in allen Templates und Routen genutzt werden.
"""

import json
import os
import threading
import time
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

def _atomic_write(p: Path, content: str) -> None:
    """Atomares Schreiben: erst Temp-Datei, dann rename — verhindert partielle Reads."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, p)

# Basis-Pfad: example.com/LLMWikiNG/wiki/<Name>/
BASE_PATH = os.getenv("LLMWIKI_BASE_PATH", "/LLMWikiNG").rstrip("/")  # -> "/LLMWikiNG"

# Multi-Wiki-Speicher
WIKIS_ROOT = PROJECT_ROOT / "wikis"
LEGACY_WIKI_DIR = PROJECT_ROOT / "wiki"
WIKI_DIR = WIKIS_ROOT / "main"  # Standard-Wiki (legacy wiki/ wird hierher migriert)

RAW_DIR = PROJECT_ROOT / "raw"
EXPORT_DIR = PROJECT_ROOT / "output_docs"
LANG_DIR = PROJECT_ROOT / "lang"
SCRATCH_DIR = PROJECT_ROOT / "scratch"
CONFIG_FILE = PROJECT_ROOT / "config.json"
DATA_DIR = PROJECT_ROOT / "data"

_WIKI_STATS_TTL_SECONDS = 60.0
_wiki_stats_lock = threading.RLock()
_wiki_stats_cache: dict[tuple[str, Path], tuple[float, dict[str, int | str]]] = {}
_WIKI_LIST_TTL_SECONDS = 2.0
_wiki_list_lock = threading.RLock()
_wiki_list_cache: tuple[float, Path, Path, list[dict]] | None = None


@contextmanager
def wiki_catalog_transaction():
    """Serialize multi-file wiki lifecycle operations with catalog updates."""
    with _wiki_list_lock:
        yield


def invalidate_wiki_list() -> None:
    """Refresh the small navigation/API catalog after wiki metadata changes."""
    global _wiki_list_cache
    with _wiki_list_lock:
        _wiki_list_cache = None


def invalidate_wiki_stats(slug: str | None = None) -> None:
    """Invalidate cached recursive wiki counts after content or metadata changes."""
    with _wiki_stats_lock:
        if slug is None:
            _wiki_stats_cache.clear()
        else:
            for key in [key for key in _wiki_stats_cache if key[0] == slug]:
                _wiki_stats_cache.pop(key, None)


def _get_wiki_stats(slug: str, root: Path) -> dict[str, int | str]:
    now = time.monotonic()
    cache_key = (slug, root.resolve())
    with _wiki_stats_lock:
        cached = _wiki_stats_cache.get(cache_key)
        if cached and now - cached[0] < _WIKI_STATS_TTL_SECONDS:
            return dict(cached[1])

        # Serialize cache refreshes. Without this guard, the first concurrent
        # requests after expiry each walk the full wiki tree independently.
        page_count = 0
        file_count = 0
        size = 0
        latest_mtime = 0.0
        for path in root.rglob("*"):
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                stat = path.stat()
                rel_parts = path.relative_to(root).parts
                file_count += 1
                size += stat.st_size
                latest_mtime = max(latest_mtime, stat.st_mtime)
                if path.suffix == ".md" and path.stem not in ("index", "log", "ingestlater") and not any(part.startswith(".") for part in rel_parts):
                    page_count += 1
            except OSError:
                continue

        from datetime import UTC, datetime
        stats: dict[str, int | str] = {
            "page_count": page_count,
            "file_count": file_count,
            "size": size,
            "last_modified": datetime.fromtimestamp(latest_mtime, tz=UTC).strftime("%Y-%m-%d %H:%M") if latest_mtime else "",
        }
        _wiki_stats_cache[cache_key] = (time.monotonic(), stats)
        return dict(stats)


def rotate_update_log(log_file: Path, data_dir: Path | None = None) -> None:
    """Sichert eine bestehende update.log als datierte Historie statt sie zu löschen.

    Die Logdatei eines fehlgeschlagenen Updates bleibt so nachvollziehbar.
    Es werden die letzten 10 Verlaufsdateien behalten, ältere entfernt.
    """
    data_dir = data_dir or DATA_DIR
    try:
        if log_file.exists() and log_file.stat().st_size > 0:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            hist = log_file.with_name(f"update-{stamp}.log")
            # Kollisionsschutz: mehrere Updates in derselben Sekunde
            # bekommen einen Zaehler-Suffix (update-...-2.log, -3.log, ...).
            n = 1
            while hist.exists():
                n += 1
                hist = log_file.with_name(f"update-{stamp}-{n}.log")
            log_file.rename(hist)
        history = sorted(data_dir.glob("update-*.log"))
        for old in history[:-10]:
            try:
                old.unlink()
            except OSError:
                pass
    except OSError:
        pass


# Projekt Matrix – persistente Volltextsuche (SQLite-Shards auf NAS)
MATRIX_DATA_ROOT = Path(os.getenv("MATRIX_DATA_ROOT", str(DATA_DIR / "matrix")))
MATRIX_SHARDS = int(os.getenv("MATRIX_SHARDS", "256"))
MATRIX_MAX_CONCURRENT_READS = int(os.getenv("MATRIX_MAX_CONCURRENT_READS", "32"))

APP_NAME = "LLMWikiNG"
APP_EDITION = "by ZeroDot1"


def _read_app_version() -> str:
    """Liest die Version aus der VERSION-Datei im Projektroot.

    Fällt auf einen hartcodierten Fallback zurück, falls die Datei fehlt.
    Damit bleiben ``config.APP_VERSION`` und die ``VERSION``-Datei stets
    synchron – ein manuelles Bump der VERSION-Datei reicht.
    """
    try:
        version_file = PROJECT_ROOT / "VERSION"
        if version_file.exists():
            return version_file.read_text(encoding="utf-8").strip() or "3.3.1.7"
    except Exception:
        pass
    return "3.3.1.7"


APP_VERSION = _read_app_version()

# ═══════════════════════════════════════════════════════════════════════════════
# MCP (Model Context Protocol) – Open Knowledge Format Server
# ═══════════════════════════════════════════════════════════════════════════════

# Steuert die Verfügbarkeit des MCP-Endpunkts und den Key dynamisch via config.json
def __getattr__(name: str) -> Any:
    if name == "ENABLE_MCP_SERVER":
        cfg = load_app_config()
        if "enable_mcp_server" in cfg:
            return bool(cfg["enable_mcp_server"])
        return os.getenv("ENABLE_MCP_SERVER", "true").lower() == "true"
    elif name == "LLMWIKING_MCP_KEY":
        cfg = load_app_config()
        if "llmwiking_mcp_key" in cfg:
            return str(cfg["llmwiking_mcp_key"])
        return os.getenv("LLMWIKING_MCP_KEY", "")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
DEFAULT_LANG = "de"  # Kann via config.json oder --lang CLI überschrieben werden

# Zur Laufzeit durch run.py gesetzt (CLI --lang / config.json)
_current_lang = {"value": DEFAULT_LANG}
_current_lang_lock = threading.Lock()


def slugify_wiki(name: str) -> str:
    """Wiki-Namen sicher machen: nur [a-z0-9-] mit Umlaut-Auflösung."""
    s = name.strip().lower()
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-") or "main"



def wiki_path(name: str = "main", create: bool = True) -> Path:
    """Liefert (und erstellt optional) das Verzeichnis eines Wikis."""
    p = WIKIS_ROOT / slugify_wiki(name)
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


def migrate_legacy_wiki() -> None:
    """Beim Start: wiki/ -> wikis/main/ (Daten bleiben erhalten)."""
    if WIKIS_ROOT.exists() and any(WIKIS_ROOT.iterdir()):
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if LEGACY_WIKI_DIR.exists() and any(LEGACY_WIKI_DIR.iterdir()):
        WIKIS_ROOT.mkdir(parents=True, exist_ok=True)
        LEGACY_WIKI_DIR.rename(WIKIS_ROOT / "main")


def get_directory_size(path: Path) -> int:
    total = 0
    for dirpath, _dirnames, filenames in Path(path).walk():
        for f in filenames:
            fp = dirpath / f
            if not fp.is_symlink():
                try:
                    total += fp.stat().st_size
                except OSError:
                    pass
    return total


def _discover_wikis_from_filesystem() -> list[dict]:
    """Sucht Wikis im Dateisystem unter WIKIS_ROOT."""
    from datetime import UTC, datetime
    discovered: list[dict] = []
    if WIKIS_ROOT.exists():
        for d in sorted(WIKIS_ROOT.iterdir()):
            if d.is_dir() and d.name not in ("all", "__all__"):
                meta = d / "wiki.json"
                name = d.name
                display = name
                desc = ""
                if meta.exists():
                    try:
                        data = json.loads(meta.read_text(encoding="utf-8"))
                        display = data.get("name", name)
                        desc = data.get("description", "")
                    except Exception:
                        pass
                discovered.append({
                    "slug": name,
                    "name": display,
                    "description": desc,
                    "created_at": datetime.now(UTC).isoformat()
                })
    return discovered


def list_wikis(*, include_stats: bool = True) -> list[dict]:
    """List existing wikis, optionally adding recursively computed statistics.

    Navigation only needs stable wiki metadata. Keeping statistics optional
    prevents every HTML request from walking every wiki tree just to render
    the sidebar.
    """
    global _wiki_list_cache
    now = time.monotonic()
    wikis_file = DATA_DIR / "wikis.json"
    with _wiki_list_lock:
        cached = _wiki_list_cache
        if (
            cached
            and cached[1] == WIKIS_ROOT
            and cached[2] == wikis_file
            and now - cached[0] < _WIKI_LIST_TTL_SECONDS
        ):
            result = [dict(wiki) for wiki in cached[3]]
        else:
            if not wikis_file.exists():
                stored_wikis = _discover_wikis_from_filesystem()
            else:
                try:
                    stored_wikis = json.loads(wikis_file.read_text(encoding="utf-8"))
                except Exception:
                    stored_wikis = []

            # A syntactically valid but unexpected JSON shape (e.g. null, an
            # object, or a list containing scalars) must not break every page
            # that builds the shared navigation context.
            if not isinstance(stored_wikis, list):
                stored_wikis = []

            result = []
            for wiki in stored_wikis:
                if not isinstance(wiki, dict):
                    continue
                slug = wiki.get("slug", "")
                if not isinstance(slug, str) or not slug or slug in ("all", "__all__"):
                    continue
                directory = WIKIS_ROOT / slug
                if directory.exists() and directory.is_dir():
                    wiki["status"] = "online"
                    result.append(wiki)
            _wiki_list_cache = (
                time.monotonic(), WIKIS_ROOT, wikis_file, [dict(wiki) for wiki in result]
            )

    if include_stats:
        for wiki in result:
            wiki.update(_get_wiki_stats(wiki["slug"], WIKIS_ROOT / wiki["slug"]))
    return result


def save_wiki_meta(name: str, display_name: str, description: str = "") -> None:
    """Speichert Anzeigename/Beschreibung eines Wikis in data/wikis.json."""
    with _wiki_list_lock:
        from datetime import UTC, datetime
        wikis_file = DATA_DIR / "wikis.json"
        wikis = list_wikis()
        found = False
        for w in wikis:
            if w["slug"] == name:
                w["name"] = display_name
                w["description"] = description
                found = True
                break
        if not found:
            wikis.append({
                "slug": name,
                "name": display_name,
                "description": description,
                "created_at": datetime.now(UTC).isoformat(),
                "page_count": 0,
                "size": 0,
                "status": "online"
            })
        # Remove dynamic fields before saving
        for w in wikis:
            w.pop("page_count", None)
            w.pop("file_count", None)
            w.pop("size", None)
            w.pop("last_modified", None)
            w.pop("status", None)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _atomic_write(wikis_file, json.dumps(wikis, indent=2, ensure_ascii=False))
        invalidate_wiki_stats(name)
        invalidate_wiki_list()
    
        # Also save to old wiki.json for backwards compatibility if needed
        meta = wiki_path(name) / "wiki.json"
        try:
            meta.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(
                meta,
                json.dumps({"name": display_name, "description": description}, indent=2, ensure_ascii=False),
            )
        except Exception:
            pass


def update_wiki_bundle(
    old_slug: str, new_slug: str, display_name: str | None, description: str | None,
) -> tuple[str, str, str]:
    """Update wiki metadata and optional directory rename as one catalog transaction.

    Returns a status (ok, missing, conflict) and the resolved name/description.
    """
    from datetime import UTC, datetime

    with _wiki_list_lock:
        old_root = wiki_path(old_slug, create=False)
        new_root = wiki_path(new_slug, create=False)
        if not old_root.is_dir():
            return "missing", "", ""
        if old_slug != new_slug and new_root.exists():
            return "conflict", "", ""

        catalog = list_wikis(include_stats=False)
        old_entry = next((w for w in catalog if w["slug"] == old_slug), None)
        name = display_name if display_name is not None else (old_entry or {}).get("name", old_slug)
        desc = description if description is not None else (old_entry or {}).get("description", "")
        if old_slug == new_slug:
            save_wiki_meta(old_slug, name, desc)
            return "ok", name, desc

        entry = dict(old_entry) if old_entry else {"created_at": datetime.now(UTC).isoformat()}
        entry.update(slug=new_slug, name=name, description=desc)
        catalog = [w for w in catalog if w["slug"] != old_slug]
        catalog.append(entry)
        for wiki in catalog:
            for key in ("page_count", "file_count", "size", "last_modified", "status"):
                wiki.pop(key, None)
        old_root.rename(new_root)
        try:
            wikis_file = DATA_DIR / "wikis.json"
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            _atomic_write(wikis_file, json.dumps(catalog, indent=2, ensure_ascii=False))
        except Exception:
            new_root.rename(old_root)
            raise
        try:
            _atomic_write(
                new_root / "wiki.json",
                json.dumps({"name": name, "description": desc}, indent=2, ensure_ascii=False),
            )
        except Exception:
            # Keep the canonical catalog authoritative, as save_wiki_meta does.
            pass
        invalidate_wiki_stats(old_slug)
        invalidate_wiki_stats(new_slug)
        invalidate_wiki_list()
        return "ok", name, desc


def delete_wiki(slug: str) -> bool:
    """Löscht ein Wiki-Verzeichnis und den Eintrag in data/wikis.json."""
    with _wiki_list_lock:
        import shutil
        from core.paths import safe_wiki_root, UnsafePathError
        if slug == "main":
            return False
        try:
            d = safe_wiki_root(slug)
        except UnsafePathError:
            return False
        existed = d.exists()
        if existed:
            shutil.rmtree(d)
        invalidate_wiki_stats(slug)
        invalidate_wiki_list()
        wikis_file = DATA_DIR / "wikis.json"
        in_json = False
        if wikis_file.exists():
            try:
                wikis = json.loads(wikis_file.read_text(encoding="utf-8"))
                initial_count = len(wikis)
                wikis = [w for w in wikis if w.get("slug") != slug]
                if len(wikis) < initial_count:
                    in_json = True
                DATA_DIR.mkdir(parents=True, exist_ok=True)
                _atomic_write(wikis_file, json.dumps(wikis, indent=2, ensure_ascii=False))
            except Exception:
                pass
        return existed or in_json


def set_default_lang(lang: str) -> None:
    with _current_lang_lock:
        _current_lang["value"] = lang


def get_default_lang() -> str:
    with _current_lang_lock:
        return _current_lang["value"]


# ═══════════════════════════════════════════════════════════════════════════════
# App-Konfiguration (config.json)
# ═══════════════════════════════════════════════════════════════════════════════

_app_config_lock = threading.RLock()
_app_config_cache: tuple[float, Path, int, dict[str, Any]] | None = None
_APP_CONFIG_CACHE_TTL_SECONDS = 2.0


def load_app_config() -> dict[str, Any]:
    """Lädt die globale App-Konfiguration aus config.json (inkl. SMTP + Sprache)."""
    global _app_config_cache
    now = time.monotonic()
    with _app_config_lock:
        cached = _app_config_cache
        if (
            cached
            and cached[1] == CONFIG_FILE
            and now - cached[0] < _APP_CONFIG_CACHE_TTL_SECONDS
        ):
            return dict(cached[3])

        try:
            config_mtime = CONFIG_FILE.stat().st_mtime_ns
        except OSError:
            config_mtime = -1
        if cached and cached[1] == CONFIG_FILE and cached[2] == config_mtime:
            _app_config_cache = (now, CONFIG_FILE, config_mtime, cached[3])
            return dict(cached[3])

        default_config = {
            "language": "en",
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
            "enable_mcp_server": os.getenv("ENABLE_MCP_SERVER", "true").lower() == "true",
            "llmwiking_mcp_key": os.getenv("LLMWIKING_MCP_KEY", ""),
            "syntax_highlighting": True,
            "enable_watcher": False,
            "enable_matrix": True,
            "ram_cache_ttl_seconds": 18000,
            "matrix": {
                "shards": 256,
                "max_concurrent_reads": 32,
                "write_batch_size": 16,
                "sqlite_journal_mode": "WAL",
                "sqlite_synchronous": "FULL",
                "sqlite_mmap_size": 0,
                "sqlite_busy_timeout": 5000,
            },
        }
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
            for key, value in default_config.items():
                data.setdefault(key, value)
            result = data
        except (OSError, json.JSONDecodeError, TypeError):
            result = default_config
        _app_config_cache = (now, CONFIG_FILE, config_mtime, dict(result))
        return dict(result)


def save_app_config(config_dict: dict[str, Any]) -> bool:
    """Speichert App-Konfigurationsparameter in config.json und setzt strikte Rechte."""
    try:
        from core.file_locks import lock_path
        with lock_path(CONFIG_FILE):
            current = load_app_config()
            current.update(config_dict)
            _atomic_write(CONFIG_FILE, json.dumps(current, indent=2, ensure_ascii=False))
            global _app_config_cache
            with _app_config_lock:
                _app_config_cache = None
            try:
                CONFIG_FILE.chmod(0o600)
            except OSError:
                pass
        return True
    except Exception:
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# Übersetzungssystem (Mehrsprachigkeit)
# ═══════════════════════════════════════════════════════════════════════════════

_translations_cache: dict[str, dict] = {}
_translations_lock = threading.RLock()
_available_languages_cache: tuple[float, dict[str, str]] | None = None
_available_languages_lock = threading.Lock()
_LANGUAGES_CACHE_TTL_SECONDS = 60.0


def get_available_languages() -> dict[str, str]:
    """Ermittelt verfügbare Sprachen aus dem lang/-Ordner."""
    global _available_languages_cache
    now = time.monotonic()
    with _available_languages_lock:
        cached = _available_languages_cache
        if cached and now - cached[0] < _LANGUAGES_CACHE_TTL_SECONDS:
            return dict(cached[1])
    langs: dict[str, str] = {}
    if LANG_DIR.exists():
        for f in sorted(LANG_DIR.iterdir()):
            if f.suffix == ".json":
                code = f.stem
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                    name = data.get("_meta", {}).get("name", code)
                    langs[code] = name
                except json.JSONDecodeError, Exception:
                    langs[code] = code
    if not langs:
        langs[DEFAULT_LANG] = "Deutsch" if DEFAULT_LANG == "de" else DEFAULT_LANG
    with _available_languages_lock:
        _available_languages_cache = (now, dict(langs))
    return dict(langs)


def load_translations(lang_code: str) -> dict:
    """Lädt die Übersetzungsdatei für eine Sprache und gibt ein dict zurück."""
    with _translations_lock:
        cached = _translations_cache.get(lang_code)
        if cached is not None:
            return cached
        filepath = LANG_DIR / f"{lang_code}.json"
        if filepath.exists():
            try:
                data = json.loads(filepath.read_text(encoding="utf-8"))
                _translations_cache[lang_code] = data
                return data
            except json.JSONDecodeError, OSError:
                pass
        if lang_code != DEFAULT_LANG:
            return load_translations(DEFAULT_LANG)
        return {}


class Translator:
    """Einfacher Übersetzer mit Punkt-Notation (z.B. 'sidebar.home').

    Usage in Templates: {{ _('sidebar.home') }} oder {{ _('index.welcome_heading') }}
    """

    def __init__(self, lang_code: str):
        self.lang_code = lang_code
        self.data = load_translations(lang_code)

    def get(self, key: str | None, default: Any = None) -> Any:
        if not key:
            return default or key
        parts = key.split(".")
        current: Any = self.data
        for part in parts:
            if isinstance(current, dict):
                current = current.get(part)
                if current is None:
                    return default or key
            else:
                return default or key
        if isinstance(current, str):
            return current
        return default or key

    def __call__(self, key: str | None, **kwargs: Any) -> Any:
        value = self.get(key)
        if kwargs and isinstance(value, str):
            try:
                return value.format(**kwargs)
            except KeyError, ValueError:
                return value
        return value


# ═══════════════════════════════════════════════════════════════════
# MCP-Tool-Berechtigungsgruppen
# ═══════════════════════════════════════════════════════════════════

MCP_TOOL_GROUPS: dict[str, dict] = {
    "minimal_core": {
        "label_de": "Minimal-Core (Empfohlen für lokale LLMs, 8 Tools)",
        "label_en": "Minimal Core (Recommended for local LLMs, 8 tools)",
        "recommended_default": True,
        "tools": [
            "okf_matrix_search",
            "okf_search",
            "okf_read_concept",
            "okf_write_concept",
            "okf_context_pack",
            "okf_audit_sources",
            "okf_discover_tools",
            "okf_call_tool",
        ],
    },
    "wiki_read": {
        "label_de": "Wikis lesen",
        "label_en": "Read Wikis",
        "tools": [
            "okf_list_wikis", "okf_list_pages", "okf_read_concept",
            "okf_wiki_stats", "okf_graph", "okf_search", "okf_export_page",
            "okf_matrix_search", "okf_context_pack", "okf_list_tags", "okf_list_pages_without_sources",
            "okf_audit_sources",
            "okf_list_source_reviews",
            "okf_list_weekly_claim_spot_check",
            "okf_maintenance_audit_status",
        ],
    },
    "wiki_write": {
        "label_de": "Wikis schreiben",
        "label_en": "Write Wikis",
        "tools": [
            "okf_create_wiki", "okf_update_wiki", "okf_update_bundle_metadata", "okf_delete_wiki",
            "okf_write_concept", "okf_delete_page", "okf_ingest_text",
            "okf_process_pending", "okf_list_pending", "okf_matrix_ingest", "okf_ingest_file",
            "okf_update_page_sources", "okf_ingest_url", "okf_flag_source_review",
            "okf_resolve_source_review",
            "okf_record_weekly_claim_spot_check",
        ],
    },
    "raw_sources": {
        "label_de": "Rohquellen",
        "label_en": "Raw Sources",
        "tools": ["okf_read_raw", "okf_list_raw", "okf_delete_raw"],
    },
    "system": {
        "label_de": "System",
        "label_en": "System",
        "tools": [
            "okf_system_status", "okf_system_sync",
            "okf_cache_stats", "okf_cache_clear", "okf_lint",
        ],
    },
    "users_admin": {
        "label_de": "Benutzer verwalten",
        "label_en": "Manage Users",
        "tools": ["okf_list_users", "okf_create_user", "okf_update_user", "okf_delete_user"],
    },
    "tailscale_admin": {
        "label_de": "Tailscale & Funnel verwalten",
        "label_en": "Manage Tailscale & Funnel",
        "tools": [
            "okf_tailscale_status", "okf_tailscale_save", "okf_tailscale_setup",
            "okf_tailscale_apply", "okf_tailscale_cert", "okf_tailscale_reset",
        ],
    },
    "api_keys_admin": {
        "label_de": "API- & MCP-Keys verwalten",
        "label_en": "Manage API & MCP Keys",
        "tools": [
            "okf_list_api_keys", "okf_create_api_key", "okf_delete_api_key",
            "okf_list_mcp_keys", "okf_create_mcp_key", "okf_delete_mcp_key",
        ],
    },
    "backup_admin": {
        "label_de": "Backups verwalten",
        "label_en": "Manage Backups",
        "tools": ["okf_list_backups", "okf_create_backup", "okf_restore_backup"],
    },
    "update_admin": {
        "label_de": "Updates ausführen",
        "label_en": "Run Updates",
        "tools": ["okf_check_update", "okf_run_update", "okf_run_update_stream"],
    },
    "audit": {
        "label_de": "Audit-Logs",
        "label_en": "Audit Logs",
        "tools": ["okf_audit_logs"],
    },
}


def resolve_lang(request_lang: str | None = None, cookie_lang: str | None = None) -> str:
    """Ermittelt die Fallback-Sprache für anonyme Requests."""
    cfg = load_app_config()
    if request_lang and request_lang in get_available_languages():
        return request_lang
    if cookie_lang and cookie_lang in get_available_languages():
        return cookie_lang
    return cfg.get("language") or get_default_lang() or DEFAULT_LANG


def normalize_mcp_tool_group(name: str) -> str:
    """Normalize MCP tool group aliases (e.g. 'minimal-core' -> 'minimal_core')."""
    cleaned = str(name or "").strip()
    if cleaned in MCP_TOOL_GROUPS:
        return cleaned
    underscored = cleaned.replace("-", "_")
    return underscored if underscored in MCP_TOOL_GROUPS else cleaned
