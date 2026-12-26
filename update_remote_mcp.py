#!/usr/bin/env python3
# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
LLMWikiNG – Remote Update via MCP (Model Context Protocol)

Verbindet sich per MCP-SSE zum Remote-Server und ruft okf_run_update auf.

Nutzt den globalen MCP-Key aus der lokalen config.json sowie einen
lokal generierten API-Key (muss auf dem Remote-Server registriert sein).
"""

import asyncio
import json
import sys
import sysconfig
from pathlib import Path

# Lokales Projekt-Root
PROJECT_ROOT = Path(__file__).resolve().parent

def load_mcp_key():
    """Read the local MCP key when called from the worker thread."""
    config_path = PROJECT_ROOT / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    return config.get("llmwiking_mcp_key", "")

REMOTE_URL = "https://zerodot1sllmwiking.tail21a7ee.ts.net/LLMWikiNG/mcp"
SSE_URL = f"{REMOTE_URL}/sse"

# Versuche einen API-Key aus den lokalen API-Keys zu entschlüsseln
def get_api_key_from_local():
    """Versucht einen lokal gespeicherten API-Key zu entschlüsseln."""
    try:
        from core.security import decrypt_api_key
        from core.storage import list_keys
        keys = list_keys()
        for k in keys:
            if k.get("encrypted_key"):
                raw = decrypt_api_key(k["encrypted_key"])
                if raw:
                    return raw
        return None
    except Exception as e:
        print(f"  [WARN] Entschlüsselung der API-Keys fehlgeschlagen: {e}")
        return None

async def main():
    if (
        sys.version_info[:2] != (3, 15)
        or sysconfig.get_config_var("Py_GIL_DISABLED") != 1
        or sys._is_gil_enabled()
    ):
        raise RuntimeError("Remote MCP updater requires CPython 3.15 Free-Threaded with the GIL disabled")
    try:
        mcp_key = await asyncio.to_thread(load_mcp_key)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[ERR] Konnte config.json nicht lesen: {exc}")
        sys.exit(1)
    if not mcp_key:
        print("[ERR] Kein MCP-Key in config.json gefunden (llmwiking_mcp_key)")
        sys.exit(1)

    print(f"[WEB] Verbinde zu Remote MCP-Server: {SSE_URL}")

    # MCP-Key und API-Key aus Kommandozeilen-Argumenten
    api_key = None
    
    if len(sys.argv) >= 3:
        mcp_key = sys.argv[1]
        api_key = sys.argv[2]
        print(" Zugangsdaten aus Argumenten übernommen.")
    elif len(sys.argv) == 2:
        api_key = sys.argv[1]
        print(" API-Key aus Argument übernommen.")
    else:
        api_key = await asyncio.to_thread(get_api_key_from_local)
        if api_key:
            print(" Lokal gespeicherten API-Key übernommen.")
        else:
            print("[ERR] Kein API-Key gefunden.")
            print("")
            print("Nutze: python3 update_remote_mcp.py [<MCP-Key>] <API-Key>")
            print("")
            print("Beispiel: python3 update_remote_mcp.py mcp_DEIN_KEY llmw_DEIN_API_KEY")
            sys.exit(1)

    try:
        from mcp.client.session import ClientSession
        from mcp.client.sse import sse_client
    except ImportError as e:
        print(f"[ERR] MCP-Client-Bibliothek nicht verfügbar: {e}")
        print("   Bitte installieren: pip install mcp")
        sys.exit(1)

    headers = {
        "X-MCP-Key": mcp_key,
        "X-API-Key": api_key,
    }

    print("\n[SYNC] Baue SSE-Verbindung auf...")
    try:
        async with sse_client(
            url=SSE_URL,
            headers=headers,
            timeout=30,
        ) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                print("[OK] Verbindung hergestellt & Session initialisiert!")
                
                # Zuerst das Update prüfen (okf_check_update)
                print("\n[SEARCH] Prüfe Update-Status...")
                try:
                    check_result = await session.call_tool("okf_check_update", arguments={})
                    for content_item in check_result.content:
                        if hasattr(content_item, 'text'):
                            print(content_item.text)
                        else:
                            print(str(content_item))
                except Exception as e:
                    print(f"  [WARN] check_update fehlgeschlagen: {e}")
                
                # Update ausführen
                print("\n[START] Führe Update aus (okf_run_update)...")
                try:
                    result = await session.call_tool("okf_run_update", arguments={})
                    print("\n[LIST] Update-Ergebnis:")
                    print("=" * 60)
                    for content_item in result.content:
                        if hasattr(content_item, 'text'):
                            print(content_item.text)
                        else:
                            print(str(content_item))
                    print("=" * 60)
                    print("\n[OK] Update erfolgreich ausgeführt!")
                except Exception as e:
                    print(f"\n[ERR] Update fehlgeschlagen: {e}")
                    import traceback
                    traceback.print_exc()
                    
    except Exception as e:
        print(f"\n[ERR] Verbindung fehlgeschlagen: {e}")
        print("\nMögliche Ursachen:")
        print("  - Falscher MCP-Key oder API-Key")
        print("  - Remote-Server nicht erreichbar")
        print("  - MCP-Server auf Remote nicht aktiviert")
        print("  - MCP-Key auf Remote ist anders als lokal")
        print("\nTipp: Prüfe den MCP-Key in den Einstellungen des Remote-Servers:")
        print("  https://zerodot1sllmwiking.tail21a7ee.ts.net/LLMWikiNG/settings")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
