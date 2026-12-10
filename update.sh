#!/bin/bash
# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
# update.sh – LLMWikiNG Update-Skript (Git-basiert)
# Holt die neueste Version via Git von GitHub und aktualisiert alle Programmdateien.
# Benutzerdaten (wikis/, raw/, output_docs/, config.json, data/, .agy.yaml) bleiben erhalten.
#
# Nutzung: ./update.sh            – Update ausführen
#          ./update.sh --check    – Nur prüfen, ob Update verfügbar ist
#
# Repository: https://github.com/ZeroDot1/LLMWikiNG

set -euo pipefail

BACKUP_DIR="${LLMWIKING_BACKUP_DIR:-/tmp/llmwiking-backup-$(date +%Y%m%d-%H%M%S)}"

# Farben
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

die() {
    echo -e "${RED}${1}${NC}" >&2
    exit 1
}

strip_ansi() {
    sed -E 's/\x1b\[[0-9;]*[a-zA-Z]//g'
}

# Prueft, ob alle in requirements.txt gelisteten Python-Pakete importierbar sind.
# Liefert 0, wenn alles vorhanden ist, sonst 1 und listet die fehlenden Module.
verify_python_deps() {
    local req_file="$1"
    local py_cmd="${2:-}"
    if [ -z "$py_cmd" ] && command -v python3.15t &>/dev/null; then
        py_cmd="$(command -v python3.15t)"
    elif [ -z "$py_cmd" ] && command -v python3t &>/dev/null; then
        py_cmd="$(command -v python3t)"
    elif [ -z "$py_cmd" ] && command -v python &>/dev/null; then
        py_cmd="$(command -v python)"
    fi
    [ -z "$py_cmd" ] && return 1
    "$py_cmd" -c 'import sys,sysconfig; raise SystemExit(sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled())' >/dev/null 2>&1 || return 1

    local mods="" missing="" pkg mod
    while IFS= read -r line; do
        line="${line%%#*}"                       # Inline-Kommentar entfernen
        line="$(echo "$line" | tr -d '[:space:]')"
        [ -z "$line" ] && continue
        case "$line" in
            -*) continue ;;                      # z. B. "-e git+..."
            git+*) continue ;;
            http*) continue ;;
        esac
        pkg="${line%%[<>=~!;]*}"                 # Versionsangaben/Env-Marker entfernen
        pkg="${pkg%%\[*}"                        # Extras entfernen (uvicorn[standard])
        pkg="$(echo "$pkg" | tr '[:upper:]' '[:lower:]' | tr '-' '_')"
        [ -z "$pkg" ] && continue
        case "$pkg" in
            pyyaml) mod="yaml" ;;
            python_multipart) mod="multipart" ;;
            argon2_cffi) mod="argon2" ;;
            python_frontmatter) mod="frontmatter" ;;
            *) mod="$pkg" ;;
        esac
        [ -z "$mod" ] && continue
        if [ -z "$mods" ]; then
            mods="$mod"
        else
            mods="$mods,$mod"
        fi
    done < "$req_file"

    [ -z "$mods" ] && return 0

    if "$py_cmd" -c "import $mods" >/dev/null 2>&1; then
        return 0
    fi
    local oldifs="$IFS"
    IFS=','
    local m
    for m in $mods; do
        if ! "$py_cmd" -c "import $m" >/dev/null 2>&1; then
            missing="$missing $m"
        fi
    done
    IFS="$oldifs"
    echo -e "    ${RED}Fehlende Python-Module:${NC}${missing}"
    return 1
}

# Projektverzeichnis ermitteln (dort, wo update.sh liegt)
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

# Persistente Update-Logdatei. data/ wird in Docker-Containern als Volume
# gemountet und existiert bei allen (auch bestehenden) Installationen.
# Die Logdatei wird NIE geloescht, damit Fehler nach einem Update nachvollziehbar bleiben.
LOG_FILE="$PROJECT_DIR/data/update.log"
mkdir -p "$PROJECT_DIR/data"
# Gesamten Output (stdout+stderr) parallel in die Logdatei schreiben.
exec > >(tee "$LOG_FILE") 2>&1

# Container-Erkennung (fuer die korrekte pip-Installation im Docker-Container)
IN_CONTAINER=0
if [ -f "/.dockerenv" ] || [ -f "/run/.containerenv" ]; then
    IN_CONTAINER=1
elif grep -qE '/(docker|lxc|containerd)/' /proc/1/cgroup 2>/dev/null; then
    IN_CONTAINER=1
fi

CURRENT_VERSION="unbekannt"
if [ -f "VERSION" ]; then
    CURRENT_VERSION=$(cat VERSION)
fi

if ! command -v git &>/dev/null; then
    die "Git nicht gefunden. Bitte installieren: sudo pacman -S git"
fi

if ! git rev-parse --git-dir &>/dev/null; then
    echo -e "  ${YELLOW}Kein Git-Repository im Ordner gefunden – initialisiere Git automatisiert...${NC}"
    git init >/dev/null 2>&1 || true
    git remote add origin https://github.com/ZeroDot1/LLMWikiNG.git 2>/dev/null || git remote set-url origin https://github.com/ZeroDot1/LLMWikiNG.git 2>/dev/null || true
fi

if [ -n "${GITHUB_TOKEN:-}" ]; then
    GITHUB_AUTH_HEADER="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 | tr -d '\n')"
    git_fetch() {
        GIT_CONFIG_COUNT=1 \
        GIT_CONFIG_KEY_0="http.https://github.com/.extraheader" \
        GIT_CONFIG_VALUE_0="$GITHUB_AUTH_HEADER" \
            git fetch origin
    }
else
    git_fetch() { git fetch origin; }
fi

REMOTE_URL=$(git remote get-url origin)
# Token in der Terminalausgabe maskieren
MASKED_URL=$(echo "$REMOTE_URL" | sed -E "s|https://[^@]+@|https://***@|")
echo -e "  Remote: ${YELLOW}${MASKED_URL}${NC}"
echo -e "  Aktuelle Version: ${YELLOW}${CURRENT_VERSION}${NC}"

if [ "${1:-}" = "--check" ]; then
    echo ""
    echo -e "  Pruefe auf Updates..."

    if ! git_fetch; then
        echo -e "${RED}Konnte Version von GitHub nicht abrufen.${NC}"
        exit 2
    fi
    REMOTE_VERSION=$(git show origin/main:VERSION 2>/dev/null || echo "unbekannt")
    REMOTE_VERSION="$(printf '%s' "$REMOTE_VERSION" | tr -d '\r\n')"

    if [ "$REMOTE_VERSION" = "unbekannt" ] || [ -z "$REMOTE_VERSION" ]; then
        echo -e "${RED}Konnte Version von GitHub nicht abrufen.${NC}"
        exit 2
    fi

    echo -e "  GitHub Version:   ${YELLOW}${REMOTE_VERSION}${NC}"
    echo ""

    if [ "$CURRENT_VERSION" = "$REMOTE_VERSION" ]; then
        echo -e "${GREEN}LLMWikiNG ist aktuell (${CURRENT_VERSION}).${NC}"
        exit 0
    else
        echo -e "${YELLOW}Update verfuegbar: ${CURRENT_VERSION} -> ${REMOTE_VERSION}${NC}"
        exit 1
    fi
fi

echo ""
echo "==========================================================="
echo "           LLMWikiNG - Selbstupdate (Git)"
echo "==========================================================="
echo ""
echo -e "  Projektverzeichnis: ${YELLOW}${PROJECT_DIR}${NC}"
echo -e "  Aktuelle Version:   ${YELLOW}${CURRENT_VERSION}${NC}"

echo ""
echo -e "  Erstelle Backup in ${YELLOW}${BACKUP_DIR}${NC}..."
mkdir -p "$BACKUP_DIR"

# Nur Benutzerdaten sichern – NICHT die Programmdateien (die werden via git reset ersetzt)
for item in data config.json .agy.yaml wikis wiki raw output_docs scratch wiki.sh; do
    if [ -e "$item" ]; then
        cp -r "$item" "$BACKUP_DIR/" 2>/dev/null || true
    fi
done

echo -e "${GREEN}Backup erstellt${NC}"
echo ""

echo -e "  Hole neueste Aenderungen von GitHub..."

# Lokale Aenderungen an Benutzerdateien stashen (data/, config.json, .agy.yaml)
# Nur stashen wenn es tatsaechlich Aenderungen gibt
STASHED=0
STASH_REF=""
# Alle lokalen Aenderungen sichern (nicht nur ausgewaehlte Dateien)
if ! git diff --quiet 2>/dev/null || ! git diff --cached --quiet 2>/dev/null; then
    echo -e "  -> Lokale Aenderungen werden gestashed..."
    # Persistent state belongs to the running installation. Exclude it from
    # both the stash and checkout replacement so concurrent agents/API calls
    # cannot have recent keys, users, config, or wiki edits reverted.
    PERSISTENT_PATHS=(
        ':(exclude)config.json'
        ':(exclude).agy.yaml'
        ':(exclude)data/**'
        ':(exclude)wikis/**'
        ':(exclude)wiki/**'
        ':(exclude)raw/**'
        ':(exclude)output_docs/**'
        ':(exclude)scratch/**'
    )
    STASH_BEFORE="$(git rev-parse -q --verify refs/stash 2>/dev/null || true)"
    git stash push -m "Auto-Stash vor Update $(date '+%Y-%m-%d %H:%M:%S')" -- . "${PERSISTENT_PATHS[@]}" 2>/dev/null || true
    STASH_AFTER="$(git rev-parse -q --verify refs/stash 2>/dev/null || true)"
    if [ -n "$STASH_AFTER" ] && [ "$STASH_AFTER" != "$STASH_BEFORE" ]; then
        STASHED=1
        STASH_REF="$STASH_AFTER"
    fi
fi

if ! git_fetch 2>&1; then
    die "Git fetch fehlgeschlagen. Bitte Netzwerk pruefen."
fi

NEW_VERSION=$(git show origin/main:VERSION 2>/dev/null || echo "unbekannt")

# Abhaengigkeiten der Zielversion VOR dem Wechsel des Checkouts installieren
# und pruefen. So bleibt der bisherige Quellcode aktiv, falls Installation
# oder Importpruefung scheitern.
PYTHON=""
for candidate in "${LLMWIKI_PYTHON:-}" "$PROJECT_DIR/.runtime/venv315t/bin/python" "$PROJECT_DIR/.venv-freethreaded/bin/python" "$(command -v python3.15t 2>/dev/null || true)" "$(command -v python3t 2>/dev/null || true)"; do
    [ -x "$candidate" ] || continue
    if "$candidate" -c 'import sys,sysconfig; raise SystemExit(sys.version_info < (3, 15) or sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled())' 2>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done
[ -n "$PYTHON" ] || {
    BOOTSTRAP_PYTHON=""
    for candidate in "$(command -v python3.15t 2>/dev/null || true)" "$(command -v python3t 2>/dev/null || true)" "$(command -v python3.15 2>/dev/null || true)" "$(command -v python3 2>/dev/null || true)"; do
        [ -x "$candidate" ] || continue
        if "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 14))' 2>/dev/null; then
            BOOTSTRAP_PYTHON="$candidate"
            break
        fi
    done
    [ -n "$BOOTSTRAP_PYTHON" ] || die "Python-3-Bootstrap fehlt; installiere uv oder nutze eine vorhandene Python-3-Laufzeit."

    RUNTIME_DIR="$PROJECT_DIR/.runtime"
    UV_BOOTSTRAP="$RUNTIME_DIR/uv-bootstrap"
    UV_BIN="$UV_BOOTSTRAP/bin/uv"
    mkdir -p "$RUNTIME_DIR"
    if ! command -v uv &>/dev/null && [ ! -x "$UV_BIN" ]; then
        echo -e "  Python 3.15 fehlt; installiere den UV-Bootstrap mit $BOOTSTRAP_PYTHON..."
        "$BOOTSTRAP_PYTHON" -m venv "$UV_BOOTSTRAP" || die "Python-3.15-Bootstrap-Umgebung konnte nicht erstellt werden."
        "$UV_BOOTSTRAP/bin/python" -m pip install --no-cache-dir uv || die "UV konnte nicht installiert werden."
    fi
    if command -v uv &>/dev/null; then
        UV_BIN="$(command -v uv)"
    fi
    [ -x "$UV_BIN" ] || die "UV-Bootstrap wurde nicht installiert."

    export UV_PYTHON_INSTALL_DIR="$RUNTIME_DIR/python"
    export UV_CACHE_DIR="$RUNTIME_DIR/cache"
    echo -e "  Installiere free-threaded Python 3.15t in $RUNTIME_DIR..."
    "$UV_BIN" python install 3.15.2+freethreaded || die "Free-threaded Python 3.15 konnte nicht installiert werden; Quellcode bleibt unveraendert."
    "$UV_BIN" venv --clear --seed --python 3.15.2+freethreaded "$RUNTIME_DIR/venv315t" || die "Python-3.15t-Laufzeitumgebung konnte nicht erstellt werden."
    PYTHON="$RUNTIME_DIR/venv315t/bin/python"
}
"$PYTHON" -c 'import sys,sysconfig; raise SystemExit(sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled())' || die "Der Python-Laufzeit-GIL ist aktiv; Update abgebrochen."
"$PYTHON" -m pip --version >/dev/null 2>&1 || die "pip fehlt fuer $PYTHON; Update abgebrochen."

CANDIDATE_REQUIREMENTS="$(mktemp)"
trap '"$PYTHON" -c '\''import pathlib,sys; pathlib.Path(sys.argv[1]).unlink(missing_ok=True)'\'' "$CANDIDATE_REQUIREMENTS"' EXIT
if ! git show origin/main:requirements.txt > "$CANDIDATE_REQUIREMENTS"; then
    die "requirements.txt der Zielversion fehlt; Update abgebrochen."
fi

echo -e "  Pruefe Abhaengigkeiten der Zielversion vor dem Dateiaustausch..."
if [[ "$PYTHON" == "$PROJECT_DIR/.runtime/venv315t/"* ]]; then
    echo -e "  Installiere Abhaengigkeiten in der Python-3.15t-Laufzeit..."
fi
if [ "$IN_CONTAINER" -eq 1 ]; then
    if ! "$PYTHON" -m pip install --no-cache-dir -r "$CANDIDATE_REQUIREMENTS" 2>&1 | tail -5; then
        die "Abhaengigkeiten konnten nicht installiert werden; bisheriger Quellcode bleibt aktiv."
    fi
elif [[ "$PYTHON" == "$PROJECT_DIR/.venv-freethreaded/"* || "$PYTHON" == "$PROJECT_DIR/.runtime/venv315t/"* ]]; then
    if ! "$PYTHON" -m pip install -r "$CANDIDATE_REQUIREMENTS" 2>&1 | tail -5; then
        die "Abhaengigkeiten konnten nicht installiert werden; bisheriger Quellcode bleibt aktiv."
    fi
else
    if ! "$PYTHON" -m pip install --user -r "$CANDIDATE_REQUIREMENTS" 2>&1 | tail -5; then
        die "Abhaengigkeiten konnten nicht installiert werden; bisheriger Quellcode bleibt aktiv."
    fi
fi
if ! verify_python_deps "$CANDIDATE_REQUIREMENTS" "$PYTHON"; then
    die "Abhaengigkeitspruefung fehlgeschlagen; bisheriger Quellcode bleibt aktiv."
fi

echo -e "  Neue Version:       ${YELLOW}${NEW_VERSION}${NC}"

echo ""
echo -e "  Aktualisiere Dateien..."

# Aktualisiere HEAD und Index, danach die getrackten Programmdateien. config.json
# ist eine persistente Konfigurationsdatei und in Docker oft als einzelne Datei
# eingebunden; sie wird deshalb beim Dateiaustausch gezielt ausgelassen.
git reset --mixed origin/main
PERSISTENT_PATHS=(
    ':(exclude)config.json'
    ':(exclude).agy.yaml'
    ':(exclude)data/**'
    ':(exclude)wikis/**'
    ':(exclude)wiki/**'
    ':(exclude)raw/**'
    ':(exclude)output_docs/**'
    ':(exclude)scratch/**'
)
git restore --source=origin/main --worktree -- . "${PERSISTENT_PATHS[@]}"
# Keep the shipped example current while preserving all live data files.
git restore --source=origin/main --worktree -- data/users.json.example 2>/dev/null || true

echo ""
echo -e "  Verifiziere die vorab installierten Python-Abhaengigkeiten..."
if [ ! -f "requirements.txt" ] || ! verify_python_deps "requirements.txt" "$PYTHON"; then
    die "Abhaengigkeiten nach dem Checkout-Wechsel nicht verifizierbar. Der Server wird nicht neu gestartet; Log pruefen: $LOG_FILE"
fi
echo -e "${GREEN}Abhaengigkeiten fuer die Zielversion sind installiert und importierbar.${NC}"

# User data and configuration were excluded from checkout replacement above.
# Leave the backup untouched as a rollback snapshot instead of copying a
# potentially stale pre-update snapshot over live files during active use.

if [ "$STASHED" -eq 1 ]; then
    echo -e "  -> Versuche gestashte Benutzerdateien wiederherzustellen..."
    git stash pop "$STASH_REF" 2>/dev/null || echo -e "${YELLOW}  Hinweis: Stash-Konflikt – manuell pruefen: git stash list${NC}"
fi

chmod +x wiki.sh start.sh tools/*.sh update.sh clean_release.sh 2>/dev/null || true

# WICHTIG: Nach git reset --hard liegt der NEUE Code auf der Platte, aber der
# laufende uvicorn-Prozess hat den ALTEN Code noch im Speicher. Ohne Neustart
# bleiben Bugs (z. B. Coroutine-500) trotz Update bestehen. Daher wird der
# Server hier sauber neu gestartet – sofern er erkannt wird.

echo ""
echo -e "  ${YELLOW}Starte Webserver neu, damit der neue Code aktiv wird...${NC}"

RESTART_DONE=0

# In einem Container nur PID 1 beenden. Die Container-Restart-Policy startet
# den aktualisierten Container erneut; ein verschachteltes start.sh koennte
# parallel zum Supervisor einen zweiten Server/Port starten.
if [ "$IN_CONTAINER" -eq 1 ]; then
    if kill -0 1 2>/dev/null; then
        echo -e "  -> Container erkannt: beende PID 1 verzoegert; Docker startet neu."
        ( sleep 2; kill -TERM 1 2>/dev/null ) &
        RESTART_DONE=1
    fi
else
    # Host-Installation: beende den vorhandenen Server und starte start.sh.
    if [ -f "$PROJECT_DIR/llmwiking.pid" ]; then
        OLD_PID=$(cat "$PROJECT_DIR/llmwiking.pid" 2>/dev/null || echo "")
        if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
            echo -e "  -> Beende laufenden uvicorn (PID $OLD_PID)..."
            kill -TERM "$OLD_PID" 2>/dev/null || true
            sleep 2
            if [ -f "$PROJECT_DIR/start.sh" ]; then
                ( cd "$PROJECT_DIR" && nohup ./start.sh >/dev/null 2>&1 & )
                RESTART_DONE=1
            fi
        fi
    fi

    if [ "$RESTART_DONE" -eq 0 ]; then
        UVICORN_PID=$(pgrep -f "uvicorn.*main:main\|uvicorn.*app:app\|gunicorn.*main\|run.py" 2>/dev/null | head -1 || true)
        if [ -n "$UVICORN_PID" ]; then
            echo -e "  -> Beende laufenden Server-Prozess (PID $UVICORN_PID)..."
            kill -TERM "$UVICORN_PID" 2>/dev/null || true
            sleep 2
            if [ -f "$PROJECT_DIR/start.sh" ]; then
                ( cd "$PROJECT_DIR" && nohup ./start.sh >/dev/null 2>&1 & )
                RESTART_DONE=1
            fi
        fi
    fi
fi

if [ "$RESTART_DONE" -eq 1 ]; then
    echo "LLMWIKING_RESTART_REQUESTED=1"
    echo -e "${YELLOW}Webserver-Neustart angefordert; Erreichbarkeit und Anmeldung nach dem Neustart separat pruefen.${NC}"
else
    echo "LLMWIKING_RESTART_REQUESTED=0"
    echo -e "${YELLOW}Kein laufender Webserver erkannt – starte ihn bei Bedarf manuell:${NC}"
    echo -e "    ./start.sh"
fi

echo ""
echo "==========================================================="
echo "           Update-Dateien installiert"
echo "==========================================================="
echo ""
echo -e "  ${YELLOW}${CURRENT_VERSION}${NC} -> ${YELLOW}${NEW_VERSION}${NC}"
echo ""
if [ "$IN_CONTAINER" -eq 1 ]; then
    echo -e "  ${YELLOW}WICHTIG: App-Update im Container abgeschlossen. Bauen/laden Sie jetzt das neue Image und erstellen Sie den Container neu.${NC}"
    echo "    Lokal: docker compose up -d --build --force-recreate"
    echo "    Release-Archiv: docker load -i <archiv>.tar && docker compose up -d --no-build --force-recreate"
    echo "    Ein Neustart allein nutzt weiterhin das alte Image. Eingebundene Datenverzeichnisse bleiben erhalten."
    echo ""
fi
echo -e "  Backup-Pfad: ${CYAN}${BACKUP_DIR}${NC}"
echo ""
if [ "$RESTART_DONE" -eq 1 ]; then
    echo -e "  ${YELLOW}Der Neustart wurde nur angefordert; die neue Instanz wurde hier nicht verifiziert.${NC}"
else
    echo -e "  ${YELLOW}-> Bitte starte den Webserver neu, falls er laeuft:${NC}"
    echo -e "    ./start.sh"
fi
echo ""
