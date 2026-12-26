#!/bin/bash
# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
# start.sh – LLMWikiNG Webserver-Starter
# by ZeroDot1 | Karpathy-Pattern | FastAPI + Matrix
#
# Nutzung:
#   ./start.sh                  → Automatisch freier Port ab 8080
#   ./start.sh 9090             → Ab Port 9090 suchen
#   ./start.sh -d               → Debug-Modus (automatisch freier Port)
#   ./start.sh 9090 -d          → Port 9090 + Debug
#   ./start.sh --lang en        → Englisch als Startsprache
#   ./start.sh 9090 --lang de   → Port 9090 + Deutsch
#   ./start.sh --reset          → Server zurücksetzen (alle User-Daten löschen)
#   ./start.sh --reset -y       → Reset ohne Nachfrage ausführen
#   ./start.sh --help           → Hilfe

set -euo pipefail

APP_NAME="LLMWikiNG"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVER_SCRIPT="$SCRIPT_DIR/run.py"
WANTED_PORT=""
DEBUG=""
LANG_ARG=""
RESET_MODE=""
RESET_FORCE=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --help|-h)
            echo "$APP_NAME – Lokaler Wiki-Webserver"
            echo ""
            echo "Verwendung:"
            echo "  ./start.sh                      Automatisch freier Port (ab 8080)"
            echo "  ./start.sh 9090                 Ab Port 9090 suchen"
            echo "  ./start.sh -d                   Debug-Modus, automatisch freier Port"
            echo "  ./start.sh 9090 -d              Debug-Modus ab Port 9090"
            echo "  ./start.sh --lang en            Startsprache (z.B. de, en)"
            echo "  ./start.sh 9090 --lang de       Port 9090 + Deutsch"
            echo "  ./start.sh --reset              Server zurücksetzen (alle User-Daten löschen)"
            echo "  ./start.sh --reset -y           Reset ohne Nachfrage ausführen"
            echo ""
            echo "Weitere Parameter werden direkt an run.py (FastAPI/uvicorn) durchgereicht."
            echo "Der Server sucht automatisch den nächsten freien Port."
            echo "Danach im Browser: http://localhost:PORT"
            exit 0
            ;;
        --lang|-l)
            if [[ -n "${2:-}" ]]; then
                LANG_ARG="--lang $2"
                shift 2
            else
                echo "[ERR] --lang benötigt einen Wert (z.B. de, en)"
                exit 1
            fi
            ;;
        -d|--debug)
            DEBUG="--debug"
            shift
            ;;
        --reset)
            RESET_MODE="yes"
            shift
            # Prüfe auf direkt folgendes -y/--yes
            if [[ "${1:-}" == "-y" || "${1:-}" == "--yes" || "${1:-}" == "-yes" ]]; then
                RESET_FORCE="yes"
                shift
            fi
            ;;
        -y|--yes|-yes)
            # Kann vor oder nach --reset stehen
            RESET_FORCE="yes"
            shift
            ;;
        -*)
            echo "[ERR] Unbekannte Option: $1"
            echo "Verwende --help für Hilfe."
            exit 1
            ;;
        *)
            # Erstes nicht-Option-Argument = Port
            if [[ -z "$WANTED_PORT" ]]; then
                WANTED_PORT="$1"
            else
                echo "[ERR] Unerwartetes Argument: $1"
                exit 1
            fi
            shift
            ;;
    esac
done

# Prüfen, ob -y/--yes vor --reset kam (z.B. ./start.sh -y --reset)
if [[ -z "$RESET_MODE" && -n "$RESET_FORCE" ]]; then
    # RESET_FORCE ohne RESET_MODE ist ungültig → ignorieren
    RESET_FORCE=""
fi

# Port default setzen falls nicht gesetzt
WANTED_PORT="${WANTED_PORT:-8080}"

if [ "${2:-}" = "-d" ] || [ "${1:-}" = "-d" ]; then
    DEBUG="--debug"
    if [ "${1:-}" = "-d" ]; then
        WANTED_PORT=8080
    fi
fi

reset_server() {
    local force="${1:-}"

    echo ""
    echo "╔══════════════════════════════════════════════════════╗"
    echo "║   [WARN]   SERVER ZURÜCKSETZEN                           ║"
    echo "╚══════════════════════════════════════════════════════╝"
    echo ""
    echo "${RED}[WARN]  ACHTUNG: Dieser Vorgang löscht unwiderruflich alle${NC}"
    echo "${RED}   Benutzerdaten: Wiki-Seiten, Rohquellen und Exporte!${NC}"
    echo ""

    if [[ "$force" != "yes" ]]; then
        echo -n "Bestätige mit 'RESET': "
        read -r confirm
        if [[ "$confirm" != "RESET" ]]; then
            echo "[ERR] Reset abgebrochen."
            exit 0
        fi
    fi

    echo ""
    echo "[SYNC] Lösche Wikis (wikis/) …"
    rm -rf "$SCRIPT_DIR/wikis"/*
    echo "[SYNC] Lösche Rohquellen (raw/) …"
    rm -rf "$SCRIPT_DIR/raw"/*
    echo "[SYNC] Lösche Exporte (output_docs/) …"
    rm -rf "$SCRIPT_DIR/output_docs"/*
    echo "[SYNC] Lösche Benutzer & API-Keys (data/) …"
    rm -rf "$SCRIPT_DIR/data"/*

    # index.md und log.md OKF-konform neu anlegen (Standard-Wiki "main")
    echo "[SYNC] Erstelle leeres Wiki-Grundgerüst …"
    mkdir -p "$SCRIPT_DIR/wikis/main" "$SCRIPT_DIR/raw" "$SCRIPT_DIR/output_docs" "$SCRIPT_DIR/data"

    cat > "$SCRIPT_DIR/wikis/main/index.md" <<-EOF
---
okf_version: "0.2"
---
# Wiki-Index

> Automatisch gepflegtes Inhaltsverzeichnis.
EOF

    cat > "$SCRIPT_DIR/wikis/main/log.md" <<-EOF
# Wiki-Aktivitätslogbuch

## $(date +%Y-%m-%d)
- **Reset**: Wiki vollständig zurückgesetzt
EOF

    # Matrix-Suchindex zurücksetzen
    echo "[SYNC] Setze Matrix-Suchindex zurück …"
    rm -rf "$SCRIPT_DIR/data/matrix"/*


    echo ""
    echo "[OK] Server erfolgreich zurückgesetzt!"
    echo "   Alle Benutzerdaten wurden gelöscht."
    echo "   Du kannst den Server jetzt neu starten: ./start.sh"
    exit 0
}

# --reset wurde angefordert
if [[ -n "$RESET_MODE" ]]; then
    reset_server "$RESET_FORCE"
fi

PYTHON=""
for candidate in "${LLMWIKI_PYTHON:-}" "$SCRIPT_DIR/.runtime/venv315t/bin/python" "$SCRIPT_DIR/.venv-freethreaded/bin/python" "$(command -v python3.15t 2>/dev/null || true)" "$(command -v python3t 2>/dev/null || true)"; do
    [[ -x "$candidate" ]] || continue
    if "$candidate" -c 'import sys,sysconfig; raise SystemExit(sys.version_info < (3, 15) or sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled())' 2>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done

if [[ -z "$PYTHON" ]]; then
    echo "[ERR] Free-threaded CPython 3.15t nicht gefunden."
    echo "   Installiere sie mit: ./bootstrap_free_threaded.sh"
    exit 1
fi

if ! "$PYTHON" -c 'import fastapi, uvicorn, multipart, jinja2, markdown, yaml, argon2, itsdangerous, mcp, sse_starlette, frontmatter, pypdf, watchdog, aiosqlite, httpx; import sys,sysconfig; raise SystemExit(sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled())' 2>/dev/null; then
    echo "[ERR] Laufzeitabhängigkeiten fehlen in $PYTHON."
    echo "   Installiere sie mit: $PYTHON -m pip install -r requirements.txt"
    exit 1
fi

if [ ! -d "$SCRIPT_DIR/wikis/main" ]; then
    echo "[WARN] Wiki-Verzeichnis nicht gefunden. Starte init..."
    if [ -f "$SCRIPT_DIR/wiki.sh" ]; then
        bash "$SCRIPT_DIR/wiki.sh" init
    else
        mkdir -p "$SCRIPT_DIR/wikis/main" "$SCRIPT_DIR/raw" "$SCRIPT_DIR/output_docs"
        echo "[DIR] Empty main wiki created."
    fi
fi

find_free_port() {
    local port="$1"
    local max_port="$((port + 99))"  # Maximal 100 Ports weit probieren

    while [ "$port" -le "$max_port" ]; do
        if command -v ss &>/dev/null; then
            if ! ss -tlnp 2>/dev/null | grep -qP ":$port "; then
                echo "$port"
                return 0
            fi
        elif command -v lsof &>/dev/null; then
            if ! lsof -i:"$port" &>/dev/null; then
                echo "$port"
                return 0
            fi
        else
            # Fallback: Einfach versuchen, eine Verbindung aufzumachen
            if ! timeout 1 bash -c "echo >/dev/tcp/127.0.0.1/$port" 2>/dev/null; then
                echo "$port"
                return 0
            fi
        fi
        port="$((port + 1))"
    done

    echo ""  # Kein freier Port gefunden
    return 1
}

PORT=$(find_free_port "$WANTED_PORT")

if [ -z "$PORT" ]; then
    echo "[ERR] Kein freier Port im Bereich $WANTED_PORT–$((WANTED_PORT + 99)) gefunden."
    exit 1
fi

# Info, wenn nicht der gewünschte Port genutzt wird
if [ "$PORT" -ne "$WANTED_PORT" ]; then
    echo "[WARN] Port $WANTED_PORT belegt – nutze stattdessen Port $PORT."
fi

echo ""
echo "╔════════════════════════════════════════════════╗"
echo "║  $APP_NAME"
echo "║  edition by ZeroDot1"
echo "║  Version $(cat "$SCRIPT_DIR/VERSION" 2>/dev/null || echo '3.3.1.7')"
echo "╠════════════════════════════════════════════════╣"
echo "║   Wikis:    $SCRIPT_DIR/wikis"
echo "║  [WEB] URL:      http://localhost:${PORT}"
echo "║  [SITE] Docs:    https://zerodot1.github.io/LLMWikiNG/"
echo "║   Stopp:    Strg+C"
echo "╚════════════════════════════════════════════════╝"
echo ""

RUN_ARGS=(--port "$PORT" --host "0.0.0.0")
[[ -n "$DEBUG" ]] && RUN_ARGS+=(--debug)
if [[ -n "$LANG_ARG" ]]; then
    # LANG_ARG is parsed below as two words to avoid word splitting elsewhere.
    RUN_ARGS+=(--lang "${LANG_ARG#--lang }")
fi
exec "$PYTHON" "$SERVER_SCRIPT" "${RUN_ARGS[@]}"
