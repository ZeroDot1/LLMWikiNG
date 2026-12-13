# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Persistenz für Benutzer, API-Keys und MCP-Keys.

Einfacher JSON-Store (passend zum bestehenden config.json-Ansatz). Bei vielen
Benutzern später auf SQLite wechselbar, ohne die storage-API zu ändern.
"""

import fcntl
import json
import os
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, UTC
from pathlib import Path

from core.config import DATA_DIR
from core.security import hash_password, gen_api_key

USERS_FILE = DATA_DIR / "users.json"
KEYS_FILE = DATA_DIR / "api_keys.json"
MCP_KEYS_FILE = DATA_DIR / "mcp_keys.json"

_storage_lock_guard = threading.Lock()
_storage_thread_locks: dict[str, threading.Lock] = {}
_last_used_lock = threading.Lock()
_last_used_state: dict[tuple[str, str], tuple[float, bool]] = {}
_LAST_USED_WRITE_INTERVAL_SECONDS = 60.0


def _thread_lock_for(path: Path) -> threading.Lock:
    key = os.fspath(path.absolute())
    with _storage_lock_guard:
        return _storage_thread_locks.setdefault(key, threading.Lock())


def claim_last_used_update(kind: str, key_id: str) -> bool:
    """Coalesce last-used writes so concurrent requests do not rewrite key JSON."""
    now = time.monotonic()
    state_key = (kind, key_id)
    with _last_used_lock:
        last_write, pending = _last_used_state.get(state_key, (0.0, False))
        if pending or now - last_write < _LAST_USED_WRITE_INTERVAL_SECONDS:
            return False
        _last_used_state[state_key] = (last_write, True)
        if len(_last_used_state) > 4096:
            cutoff = now - 3600
            for old_key, (written, is_pending) in tuple(_last_used_state.items()):
                if not is_pending and written < cutoff:
                    _last_used_state.pop(old_key, None)
        return True


def finish_last_used_update(kind: str, key_id: str, *, saved: bool) -> None:
    state_key = (kind, key_id)
    with _last_used_lock:
        previous, _pending = _last_used_state.get(state_key, (0.0, False))
        _last_used_state[state_key] = (time.monotonic() if saved else previous, False)


@contextmanager
def _locked_write(path: Path):
    """Atomares Schreiben mit Process- und Thread-Lock."""
    with _thread_lock_for(path):
        lock_path = path.with_suffix(".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            lock_file = open(lock_path, "w", encoding="utf-8")
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            except OSError:
                lock_file.close()
                raise
        except OSError:
            yield
            return
        with lock_file:
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)



def _load(p: Path, default):
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default


def _write(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def _save(p: Path, data) -> None:
    with _locked_write(p):
        _write(p, data)


def list_users() -> list[dict]:
    return _load(USERS_FILE, [])


def save_users(users: list[dict]) -> None:
    _save(USERS_FILE, users)


def get_user(user_id: str) -> dict | None:
    return next((u for u in list_users() if u.get("id") == user_id), None)


def get_user_by_name(username: str) -> dict | None:
    return next((u for u in list_users() if u.get("username", "").lower() == username.lower()), None)


def create_user(username: str, password: str, role: str = "admin", language: str = "de") -> dict:
    with _locked_write(USERS_FILE):
        users = list_users()
        user = _append_new_user(users, username, password, role, language)
        _write(USERS_FILE, users)
        return user


def _append_new_user(users: list[dict], username: str, password: str,
                     role: str, language: str = "de") -> dict:
    if any(u.get("username", "").lower() == username.lower() for u in users):
        raise ValueError("Benutzer existiert bereits")
    user = {
        "id": secrets.token_hex(8),
        "username": username,
        "password_hash": hash_password(password),
        "role": role,
        "language": language,
        "active": True,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    users.append(user)
    return user


def register_user(username: str, password: str, *, first_only: bool = False) -> dict:
    """Decide first-admin status and create the user under one storage lock."""
    from core.config import load_app_config, save_app_config

    with _locked_write(USERS_FILE):
        users = list_users()
        is_first = not users
        if first_only and not is_first:
            raise ValueError("Administrator wurde bereits eingerichtet")
        cfg = load_app_config()
        if not is_first and not cfg.get("registration_enabled", True):
            raise PermissionError("Registrierung deaktiviert")
        user = _append_new_user(users, username, password,
                                "admin" if is_first else "editor")
        _write(USERS_FILE, users)
        if is_first:
            settings = {"registration_enabled": False}
            if not cfg.get("secret_key"):
                settings["secret_key"] = secrets.token_hex(32)
            if not save_app_config(settings):
                raise OSError("Registrierungseinstellungen konnten nicht gespeichert werden")
        return user


def update_user(user_id: str, **changes) -> dict | None:
    with _locked_write(USERS_FILE):
        users = list_users()
        for u in users:
            if u.get("id") == user_id:
                new_name = changes.get("username")
                if new_name and any(
                    other.get("id") != user_id
                    and other.get("username", "").lower() == new_name.lower()
                    for other in users
                ):
                    raise ValueError("Benutzername bereits vergeben")
                if u.get("role") == "admin" and u.get("active", True) and (
                    changes.get("role", "admin") != "admin"
                    or not changes.get("active", True)
                ) and not any(
                    other.get("id") != user_id
                    and other.get("role") == "admin"
                    and other.get("active", True)
                    for other in users
                ):
                    raise ValueError("Es muss mindestens ein aktiver Administrator bleiben")
                if "password" in changes:
                    u["password_hash"] = hash_password(changes.pop("password"))
                u.update(changes)
                _write(USERS_FILE, users)
                return u
    return None


def delete_user(user_id: str) -> None:
    with _locked_write(USERS_FILE):
        users = list_users()
        target = next((u for u in users if u.get("id") == user_id), None)
        if target is None:
            return
        if target.get("role") == "admin" and target.get("active", True) and not any(
            u.get("id") != user_id
            and u.get("role") == "admin"
            and u.get("active", True)
            for u in users
        ):
            raise ValueError("Der letzte Administrator kann nicht gelöscht werden")
        _write(USERS_FILE, [u for u in users if u.get("id") != user_id])


def list_keys() -> list[dict]:
    return _load(KEYS_FILE, [])


def save_keys(keys: list[dict]) -> None:
    _save(KEYS_FILE, keys)


def create_key(user_id: str, name: str, require_password: bool = False,
                scopes: list[str] | None = None) -> tuple[dict, str]:
    from core.security import encrypt_api_key
    raw, h = gen_api_key()
    key = {
        "id": secrets.token_hex(8),
        "hash": h,
        "encrypted_key": encrypt_api_key(raw),
        "user_id": user_id,
        "name": name,
        "require_password": require_password,
        "scopes": scopes or ["read", "write"],
        "active": True,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "last_used": None,
    }
    with _locked_write(KEYS_FILE):
        keys = list_keys()
        keys.append(key)
        _write(KEYS_FILE, keys)
    return key, raw



def delete_key(key_id: str) -> None:
    with _locked_write(KEYS_FILE):
        keys = [k for k in list_keys() if k["id"] != key_id]
        _write(KEYS_FILE, keys)


def update_key(key_id: str, **changes) -> dict | None:
    """Update one API-key record atomically across threads and processes."""
    with _locked_write(KEYS_FILE):
        keys = list_keys()
        for key in keys:
            if key.get("id") == key_id:
                key.update(changes)
                _write(KEYS_FILE, keys)
                return key
    return None


def delete_all_keys() -> int:
    """Löscht alle REST-API-Keys. Gibt die Anzahl gelöschter Keys zurück."""
    with _locked_write(KEYS_FILE):
        keys = list_keys()
        _write(KEYS_FILE, [])
        return len(keys)


def get_key_by_hash(h: str) -> dict | None:
    return next((k for k in list_keys() if k["hash"] == h and k["active"]), None)


# ═══════════════════════════════════════════════════════════════════
# MCP-Key-Verwaltung
# ═══════════════════════════════════════════════════════════════════

def _load_mcp_data() -> dict:
    """Lädt die MCP-Key-Datenstruktur (Keys-Liste + Legacy-Key)."""
    raw = _load(MCP_KEYS_FILE, {"mcp_keys": [], "legacy_mcp_key": ""})
    if isinstance(raw, list):
        return {"mcp_keys": raw, "legacy_mcp_key": ""}
    if not isinstance(raw, dict):
        return {"mcp_keys": [], "legacy_mcp_key": ""}
    return raw


def _save_mcp_data(data: dict) -> None:
    """Speichert die MCP-Key-Datenstruktur."""
    _save(MCP_KEYS_FILE, data)


def list_mcp_keys() -> list[dict]:
    """Gibt die Liste aller MCP-Keys zurück."""
    return _load_mcp_data().get("mcp_keys", [])


def get_mcp_key(key_id: str) -> dict | None:
    """Sucht einen MCP-Key anhand der ID."""
    return next((k for k in list_mcp_keys() if k["id"] == key_id), None)


def get_mcp_key_by_hash(h: str) -> dict | None:
    """Sucht einen MCP-Key anhand des Hashes (aktive Keys nur)."""
    return next((k for k in list_mcp_keys() if k["hash"] == h and k.get("active", True)), None)


def create_mcp_key(user_id: str, name: str, allowed_tools: list[str] | None = None) -> tuple[dict, str]:
    """Erstellt einen neuen MCP-Key. Gibt (key_obj, raw_key) zurück."""
    from core.security import gen_mcp_key, encrypt_mcp_key

    raw, h = gen_mcp_key()
    key = {
        "id": secrets.token_hex(8),
        "hash": h,
        "encrypted_key": encrypt_mcp_key(raw),
        "user_id": user_id,
        "name": name,
        "allowed_tools": allowed_tools or [],  # Leer = alle Tools erlaubt
        "active": True,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "last_used": None,
    }
    with _locked_write(MCP_KEYS_FILE):
        data = _load_mcp_data()
        data.setdefault("mcp_keys", []).append(key)
        _write(MCP_KEYS_FILE, data)
    return key, raw


def delete_mcp_key(key_id: str) -> bool:
    """Löscht einen MCP-Key anhand der ID. Gibt True zurück wenn gefunden und gelöscht."""
    with _locked_write(MCP_KEYS_FILE):
        data = _load_mcp_data()
        old_len = len(data.get("mcp_keys", []))
        data["mcp_keys"] = [k for k in data.get("mcp_keys", []) if k["id"] != key_id]
        deleted = len(data["mcp_keys"]) < old_len
        if deleted:
            _write(MCP_KEYS_FILE, data)
        return deleted


def delete_all_mcp_keys() -> int:
    """Löscht alle MCP-Keys. Gibt Anzahl gelöschter Keys zurück."""
    with _locked_write(MCP_KEYS_FILE):
        data = _load_mcp_data()
        count = len(data.get("mcp_keys", []))
        data["mcp_keys"] = []
        _write(MCP_KEYS_FILE, data)
        return count


def update_mcp_key(key_id: str, **changes) -> dict | None:
    """Aktualisiert ein MCP-Key-Feld. Gibt das aktualisierte Objekt zurück."""
    with _locked_write(MCP_KEYS_FILE):
        data = _load_mcp_data()
        for k in data.get("mcp_keys", []):
            if k["id"] == key_id:
                k.update(changes)
                _write(MCP_KEYS_FILE, data)
                return k
    return None


def get_legacy_mcp_key() -> str:
    """Gibt den legacy globalen MCP-Key zurück (für Rückwärtskompatibilität)."""
    return _load_mcp_data().get("legacy_mcp_key", "")


def set_legacy_mcp_key(key: str) -> None:
    """Speichert den legacy globalen MCP-Key."""
    with _locked_write(MCP_KEYS_FILE):
        data = _load_mcp_data()
        data["legacy_mcp_key"] = key
        _write(MCP_KEYS_FILE, data)
