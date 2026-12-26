#!/bin/bash
# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
# wiki.sh – Vollständiges All-in-One CLI für das LLM Wiki (Karpathy-Pattern)
# Integration: Matrix-Suche, Ingest, Export, Lint, Ollama/agy/opencode
#
# Nutzung: ./wiki.sh [befehl] [parameter]
#
# Befehle:
#   init                – Ordner anlegen + Matrix-Suchindex initialisieren
#   sync                – Matrix-Index aktualisieren
#   search "text"       – Token-sparende Matrix-Volltextsuche (JSON)
#   export <datei>      – Datei lesen + nach output_docs/ exportieren
#   list                – Alle Wiki-Dokumente anzeigen
#   ingest <quelldatei> – Neue Quelle einspielen (kopiert nach raw/, fasst zusammen, updatet Index + Log)
#   lint                – Wiki-Gesundheitscheck (orphane Seiten, Querverweise, Statistik)
#   status              – Wiki-Statistiken anzeigen
#   config              – Aktuelle Konfiguration anzeigen
#   help                – Diese Hilfe

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$SCRIPT_DIR}"
export PROJECT_ROOT
if [[ -n "${LLMWIKI_PYTHON:-}" ]]; then
    PYTHON="$LLMWIKI_PYTHON"
else
    PYTHON=""
    for candidate in "$PROJECT_ROOT/.runtime/venv315t/bin/python" "$PROJECT_ROOT/.venv-freethreaded/bin/python" "$(command -v python3.15t 2>/dev/null || true)" "$(command -v python3t 2>/dev/null || true)"; do
        [[ -x "$candidate" ]] || continue
        if "$candidate" -c 'import sys,sysconfig; raise SystemExit(sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled())' 2>/dev/null; then
            PYTHON="$candidate"
            break
        fi
    done
fi
if [[ -z "$PYTHON" ]] || ! "$PYTHON" -c 'import sys,sysconfig; raise SystemExit(sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled())' 2>/dev/null; then
    echo "Free-threaded CPython (Python 3.15t) is required. Run ./start.sh or set LLMWIKI_PYTHON." >&2
    exit 1
fi

VERSION="3.3.1.7"


WIKI_SLUG="${WIKI_SLUG:-main}"
WIKIS_ROOT="${WIKIS_ROOT:-./wikis}"
WIKI_DIR="${WIKI_DIR:-${WIKIS_ROOT}/${WIKI_SLUG}}"
RAW_DIR="${RAW_DIR:-./raw}"
EXPORT_DIR="${EXPORT_DIR:-./output_docs}"

# LLM-Backend (erkannt: ollama, agy, opencode)
# Für Ingest-Zusammenfassungen / Lint-Analysen
LLM_BACKEND="${LLM_BACKEND:-ollama}"
OLLAMA_MODEL="${OLLAMA_MODEL:-llama3.2:3b}"

GREEN='\033[0;32m'
RED='\033[0;31m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Datum im ISO-Format
today()    { date +%Y-%m-%d; }
now_iso()  { date +%Y-%m-%dT%H:%M:%S; }

# Argument-Parsing: --wiki <slug> vor dem Befehl
_args=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --wiki)
      WIKI_SLUG="$2"
      WIKI_DIR="${WIKIS_ROOT}/${WIKI_SLUG}"
      shift 2
      ;;
    *)
      _args+=("$1")
      shift
      ;;
  esac
done
set -- "${_args[@]}"

check_cmd() {
    if ! command -v "$1" &>/dev/null; then
        echo -e "${RED}[ERR] '$1' nicht gefunden. Bitte installieren: $2${NC}"
        return 1
    fi
}

slugify() {
    echo "$1" \
        | sed 's/[/@#!$%^&*()]//g' \
        | tr '[:upper:]' '[:lower:]' \
        | sed 's/[ä]/ae/g; s/[ö]/oe/g; s/[ü]/ue/g; s/[ß]/ss/g' \
        | sed 's/[^a-z0-9]/-/g' \
        | sed 's/--*/-/g; s/^-//; s/-$//'
}

basename_noext() {
    local f=$(basename "$1")
    echo "${f%.*}"
}

llm_available() {
    case "$LLM_BACKEND" in
        ollama)  command -v ollama &>/dev/null && ollama list &>/dev/null ;;
        agy)     command -v agy &>/dev/null ;;
        opencode) command -v opencode &>/dev/null ;;
        *)       return 1 ;;
    esac
}

llm_summarize() {
    local text="$1"
    local title="${2:-Unbekannte Quelle}"
    local guidance="${3:-Schreibe eine präzise, menschenlesbare Zusammenfassung in der Sprache der Quelle. Erfinde keine Fakten oder Quellen.}"

    case "$LLM_BACKEND" in
        ollama)
            if command -v ollama &>/dev/null; then
                # Timeout schützt vor endlosem Hängen, falls ollama
                # nicht erreichbar ist (Modell nicht geladen, Server tot).
                timeout 110 ollama run "$OLLAMA_MODEL" \
                    "$guidance

Du bereitest eine menschenlesbare Wiki-Seite nach OKF v0.3 vor. Schreibe eine präzise Zusammenfassung mit höchstens fünf Sätzen in der Sprache der Quelle. Bewahre Namen, Zahlen, Daten und Einschränkungen korrekt. Trenne belegte Fakten von Interpretationen, erfinde keine Details und kennzeichne Unsicherheit. Gib nur den Zusammenfassungstext zurück, keine Tags und keinen Quellenblock. Die Anwendung erzeugt sachliche Tags, ergänzt Datum und Uhrzeit in UTC und schreibt alle verifizierten Quellen in YAML-Metadaten sowie in einen klar abgetrennten Quellenblock am Seitenende. Erfinde oder verändere keine Quellenangaben.

Titel: $title

Text:
$text" 2>/dev/null || echo "_Zusammenfassung nicht verfügbar (ollama nicht erreichbar)_"
            else
                echo "_Zusammenfassung nicht verfügbar (ollama nicht installiert)_"
            fi
            ;;
        agy|opencode)
            echo "_Zusammenfassung via $LLM_BACKEND möglich (manuell auslösbar)_"
            ;;
        *)
            echo "_Kein LLM-Backend konfiguriert_"
            ;;
    esac
}

extractive_summary() {
    "$PYTHON" -c '
import html
import re
import sys

text = html.unescape(sys.stdin.read())
text = re.sub(r"!\[([^]]*)\]\([^)]+\)", r"\1", text)
text = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", text)
text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)
text = re.sub(r"(?m)^\s{0,3}[>*+-]\s+", "", text)
text = re.sub(r"[`*_~]", "", text)
text = re.sub(r"\s+", " ", text).strip()
sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
summary = " ".join(sentences[:4]) if sentences else text
if len(summary) > 900:
    summary = summary[:897].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."
print(summary)
'
}

update_index() {
    local wiki_name=$(basename "$WIKI_DIR")
    "$PYTHON" -c "import sys; sys.path.insert(0, './backend'); from services.sync import regenerate_index; regenerate_index('$wiki_name')"
    echo -e "${GREEN}[OK] index.md aktualisiert (via Python/OKF)${NC}"
}

append_log() {
    local action="$1"    # z. B. "ingest", "lint", "query"
    local title="$2"
    local details="${3:-}"
    local wiki_name=$(basename "$WIKI_DIR")
    "$PYTHON" -c "import sys; sys.path.insert(0, './backend'); from services.sync import append_okf_log; append_okf_log('$action', '$title', '$details', '$wiki_name')"
    echo -e "${GREEN}[OK] log.md aktualisiert (via Python/OKF)${NC}"
}

show_help() {
    echo -e "${BLUE}╔══════════════════════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║      LLMWikiNG CLI – v${VERSION}                     ║${NC}"
    echo -e "${BLUE}║      Karpathy-Pattern mit Matrix                      ║${NC}"
    echo -e "${BLUE}║      https://zerodot1.github.io/LLMWikiNG/            ║${NC}"
    echo -e "${BLUE}╚══════════════════════════════════════════════════════╝${NC}"
    echo ""
    echo -e "${CYAN}Verwendung:${NC} $0 [befehl] [parameter]"
    echo ""
    echo -e "${YELLOW}Kern-Befehle:${NC}"
    echo "  search \"text\"         [SEARCH]  Matrix-Volltextsuche (FTS5). JSON-Ausgabe (token-sparend!)"
    echo "  export <datei>         [DOC]  Datei lesen + nach $EXPORT_DIR exportieren"
    echo "  ingest <quelldatei>    [IN]  Neue Quelle einspielen (raw/ + wiki/ + index + log)"
    echo "  lint                   [HEALTH]  Wiki-Gesundheitscheck (orphane Seiten, Statistik)"
    echo ""
    echo -e "${YELLOW}Verwaltung:${NC}"
    echo "  init                   [START]  Ordner anlegen + Matrix-Suchindex initialisieren"
    echo "  sync                   [SYNC]  Matrix-Index aktualisieren"
    echo "  reindex                  index.md neu aufbauen (nach manuellen Änderungen)"
    echo "  matrix-rebuild         [FAST]  Matrix-Index neu aufbauen (persistente Volltextsuche)"
    echo "  list                   [LIST]  Alle Wiki-Dokumente anzeigen"
    echo "  status                 [STATS]  Wiki-Statistiken"
    echo "  config                 [CFG]   Konfiguration anzeigen"
    echo "  reset|--reset          [WARN]   Setzt das Wiki zurück (löscht alle User-Dokumente)"
    echo "  update                 ⬇  LLMWikiNG via GitHub aktualisieren (curl)"
    echo "  help                     Diese Hilfe"
    echo ""
    echo -e "${YELLOW}Beispiele:${NC}"
    echo "  $0 init"
    echo '  $0 search "Arch Linux Installation"'
    echo "  $0 export llm-wiki.md"
    echo "  $0 ingest ~/Dokumente/artikel.md"
    echo "  $0 lint"
    echo "  $0 status"
    echo "  $0 --wiki mysite status"
    echo ""
    echo -e "${CYAN}Umgebungsvariablen:${NC}"
    echo "  LLM_BACKEND=ollama|agy|opencode  (Standard: ollama)"
    echo "  OLLAMA_MODEL=llama3.2:3b          (Standard: llama3.2:3b)"
    echo "  WIKI_SLUG=mywiki                    (Standard: main)"
    echo "  WIKIS_ROOT=./wikis                  (Standard: ./wikis)"
}

init_wiki() {
    echo -e "${YELLOW}[START] Initialisiere LLM-Wiki-Struktur...${NC}"

    mkdir -p "$WIKI_DIR" "$RAW_DIR" "$EXPORT_DIR"
    echo -e "${GREEN}[OK] Ordner:${NC}"
    echo "   • $WIKI_DIR      – Wiki-Seiten"
    echo "   • $RAW_DIR       – Rohquellen (immutable)"
    echo "   • $EXPORT_DIR    – Exportierte Dokumente"

    if [ ! -f "$WIKI_DIR/index.md" ]; then
        cat > "$WIKI_DIR/index.md" <<-EOF
---
okf_version: "0.2"
---
# Wiki-Index

> Automatisch gepflegtes Inhaltsverzeichnis.
> Aktualisiert am $(today).

## Statistik

- **Seiten gesamt:** 0
- **Letzte Aktualisierung:** $(today)
EOF
        echo -e "${GREEN}[OK] index.md angelegt (OKF-konform)${NC}"
    fi

    if [ ! -f "$WIKI_DIR/log.md" ]; then
        cat > "$WIKI_DIR/log.md" <<-EOF
---
okf_version: "0.2"
---
# Wiki-Aktivitätslogbuch

## $(today)
- **Init**: LLM-Wiki eingerichtet — Initiales Setup mit wiki.sh, Matrix-Index, raw/- und output_docs/-Ordnern
EOF
        echo -e "${GREEN}[OK] log.md angelegt (OKF-konform)${NC}"
    fi

    echo -e "${YELLOW}[SEARCH] Prüfe Matrix-Suchindex...${NC}"
    if [ -d "data/matrix" ] && ls data/matrix/*_shard_*.db &>/dev/null 2>&1; then
        echo -e "${GREEN}[OK] Matrix-Index bereits vorhanden${NC}"
    else
        echo -e "${YELLOW}[PKG] Erstelle Matrix-Suchindex...${NC}"
        "$PYTHON" scripts/bootstrap_matrix.py --wiki "$WIKI_SLUG" 2>/dev/null || \
            echo -e "${YELLOW}[WARN] Matrix-Index kann später via 'wiki.sh matrix-rebuild' aufgebaut werden${NC}"
    fi

    echo -e "${YELLOW}[SEARCH] Prüfe LLM-Backend...${NC}"
    case "$LLM_BACKEND" in
        ollama)
            if command -v ollama &>/dev/null; then
                local models=$(ollama list 2>/dev/null | head -5 || true)
                echo -e "${GREEN}[OK] ollama verfügbar${NC}"
                if [ -n "$models" ]; then
                    echo "   Modelle:"
                    echo "$models" | tail -n +2 | while read -r line; do
                        echo "   • $line"
                    done
                fi
            else
                echo -e "${YELLOW}[WARN] ollama nicht installiert (optional für KI-Zusammenfassungen)${NC}"
            fi
            ;;
        agy)
            command -v agy &>/dev/null && echo -e "${GREEN}[OK] agy verfügbar${NC}" \
                || echo -e "${YELLOW}[WARN] agy nicht gefunden${NC}"
            ;;
        opencode)
            command -v opencode &>/dev/null && echo -e "${GREEN}[OK] opencode verfügbar${NC}" \
                || echo -e "${YELLOW}[WARN] opencode nicht gefunden${NC}"
            ;;
    esac

    sync_wiki
    echo -e "${GREEN}[OK] Initialisierung abgeschlossen!${NC}"
}

sync_wiki() {
    local wiki_name=$(basename "$WIKI_DIR")
    echo -e "${YELLOW}[SYNC] Aktualisiere Matrix-Index...${NC}"
    "$PYTHON" -c "
import sys, asyncio
sys.path.insert(0, './backend')
from services.sync import do_matrix_sync_async
from services.matrix_indexer import MatrixIndexer

async def run():
    indexer = MatrixIndexer()
    await indexer.start()
    try:
        await do_matrix_sync_async('$wiki_name', force=False, matrix_indexer=indexer)
    finally:
        await indexer.stop()

asyncio.run(run())
" 2>/dev/null || true
    echo -e "${GREEN}[OK] Matrix-Index aktualisiert${NC}"
}


search_wiki() {
    local QUERY=$1
    if [ -z "$QUERY" ]; then
        echo -e "${RED}[ERR] Fehler: Kein Suchbegriff angegeben.${NC}"
        echo "Usage: $0 search \"Suchbegriff\""
        exit 1
    fi

    "$PYTHON" -c "
import sys, json
sys.path.insert(0, './backend')
from services.search import search_wiki as sw
res = sw('''$QUERY''', wiki='''$WIKI_SLUG''')
print(json.dumps(res, ensure_ascii=False, indent=2))
" 2>/dev/null || {
        echo -e "${RED}[ERR] Suche fehlgeschlagen (Matrix-Index nicht verfügbar)${NC}"
        exit 1
    }
}

export_wiki() {
    local FILE=$1
    if [ -z "$FILE" ]; then
        echo -e "${RED}[ERR] Fehler: Keine Datei angegeben.${NC}"
        echo "Usage: $0 export [dateiname oder pfad]"
        exit 1
    fi

    local TARGET_PATH="$FILE"
    if [ ! -f "$TARGET_PATH" ]; then
        local BASENAME=$(basename "$FILE")
        if [ -f "$WIKI_DIR/$BASENAME" ]; then
            TARGET_PATH="$WIKI_DIR/$BASENAME"
        elif [ -f "$WIKI_DIR/$FILE" ]; then
            TARGET_PATH="$WIKI_DIR/$FILE"
        fi
    fi

    if [ ! -f "$TARGET_PATH" ]; then
        echo -e "${RED}[ERR] Fehler: Datei '$FILE' nicht gefunden.${NC}"
        echo "Vorhandene Wiki-Dateien:"
        list_wiki
        exit 1
    fi

    local FILENAME=$(basename "$TARGET_PATH")
    local DEST="$EXPORT_DIR/$FILENAME"

    cp "$TARGET_PATH" "$DEST"

    echo "--- SYSTEM INFO: � Datei erfolgreich nach $DEST kopiert ---"
    echo "--- INHALT START ---"
    cat "$TARGET_PATH"
    echo "--- INHALT ENDE ---"
}

list_wiki() {
    local files=$(find "$WIKI_DIR" -type f -name "*.md" \
        ! -name "index.md" ! -name "log.md" \
        | sed "s%^$WIKI_DIR/%%" | sort)
    local index_only=$(find "$WIKI_DIR" -maxdepth 1 -name "index.md" | wc -l)
    local log_only=$(find "$WIKI_DIR" -maxdepth 1 -name "log.md" | wc -l)

    if [ -z "$files" ]; then
        echo -e "${YELLOW}[EMPTY] Keine Inhaltsseiten im Wiki gefunden.${NC}"
        echo "   (index.md und log.md sind Verwaltungsdateien)"
    else
        echo -e "${BLUE}=== Wiki-Dokumente ===${NC}"
        echo "$files"
    fi
    echo ""
    echo -e "${CYAN}Verwaltung:${NC} index.md, log.md"
}

ingest_wiki() {
    local SOURCE_FILE="$1"

    if [ -z "$SOURCE_FILE" ]; then
        echo -e "${RED}[ERR] Fehler: Keine Quelldatei angegeben.${NC}"
        echo "Usage: $0 ingest /pfad/zur/quelldatei.(md|txt|pdf|epub)"
        echo "       $0 ingest /pfad/zur/quelldatei.epub --title \"Mein Titel\""
        exit 1
    fi

    if [ ! -f "$SOURCE_FILE" ]; then
        echo -e "${RED}[ERR] Fehler: Datei '$SOURCE_FILE' nicht gefunden.${NC}"
        exit 1
    fi

    local CUSTOM_TITLE=""
    if [ "${2:-}" = "--title" ] && [ -n "${3:-}" ]; then
        CUSTOM_TITLE="$3"
    fi

    echo -e "${YELLOW}[IN] Ingest: $SOURCE_FILE${NC}"

    local SOURCE_BASENAME=$(basename "$SOURCE_FILE")
    # Verhindere rekursive Präfix-Akkumulation (z.B. 2026-07-21-2026-07-21-...)
    local CLEAN_BASENAME=$(echo "$SOURCE_BASENAME" | sed -E 's/^([0-9]{4}-[0-9]{2}-[0-9]{2}-)+//')
    local RAW_NAME="$(today)-${CLEAN_BASENAME}"
    local WIKI_NAME=$(basename "$WIKI_DIR")
    local TARGET_RAW_DIR="$RAW_DIR/$WIKI_NAME"
    local RAW_PATH="$TARGET_RAW_DIR/$RAW_NAME"
    local SOURCE_RESOURCE="${INGEST_SOURCE_RESOURCE:-/raw/$WIKI_NAME/$RAW_NAME}"
    local SOURCE_TITLE="${INGEST_SOURCE_TITLE:-$SOURCE_BASENAME}"

    mkdir -p "$TARGET_RAW_DIR"
    if [ -z "${INGEST_SOURCE_RESOURCE:-}" ] && [ "$(realpath "$SOURCE_FILE" 2>/dev/null)" != "$(realpath "$RAW_PATH" 2>/dev/null)" ]; then
        cp "$SOURCE_FILE" "$RAW_PATH"
    elif [ -n "${INGEST_SOURCE_RESOURCE:-}" ]; then
        RAW_NAME=$(basename "$INGEST_SOURCE_RESOURCE")
        SOURCE_BASENAME="$SOURCE_TITLE"
        RAW_PATH="$PROJECT_ROOT$INGEST_SOURCE_RESOURCE"
    fi
    echo -e "${GREEN}[OK] Quelle archiviert: $RAW_PATH${NC}"

    local SOURCE_TEXT
    # EPUB/PDF are binary formats and must be converted before cleaning,
    # chunking, tagging, and LLM summarisation. Plain text remains lossless.
    SOURCE_TEXT=$("$PYTHON" - "$SOURCE_FILE" <<'PY'
import re
import os
import subprocess
import sys
from pathlib import Path

path = Path(sys.argv[1])
suffix = path.suffix.lower()

if suffix == ".pdf":
    try:
        result = subprocess.run(
            ["pdftotext", str(path), "-"],
            check=True, capture_output=True, text=True,
        )
        text = result.stdout
    except (FileNotFoundError, subprocess.CalledProcessError):
        try:
            from pypdf import PdfReader
            text = "\n\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        except Exception as exc:
            raise SystemExit(f"PDF extraction failed: {exc}. Install pypdf or Poppler.")
    if not text.strip():
        raise SystemExit("PDF contains no extractable text; OCR is required before ingestion.")
elif suffix == ".epub":
    try:
        sys.path.insert(0, str(Path(os.environ.get("PROJECT_ROOT", Path.cwd())) / "backend"))
        from services.epub import extract_epub_text
        text = extract_epub_text(str(path))
    except Exception as exc:
        raise SystemExit(f"EPUB extraction failed: {exc}")
elif suffix in {".html", ".htm", ".xhtml"}:
    from html.parser import HTMLParser
    class ReadableHTML(HTMLParser):
        skip = {"script", "style", "nav", "header", "footer", "form", "svg", "noscript"}
        void = {"br", "hr", "img", "meta", "link", "input"}
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.depth = 0
            self.parts = []
        def handle_starttag(self, tag, attrs):
            if self.depth:
                if tag not in self.void:
                    self.depth += 1
            elif tag in self.skip:
                self.depth = 1
            elif tag in {"p", "div", "article", "section", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6"}:
                self.parts.append("\n\n")
        def handle_endtag(self, tag):
            if self.depth:
                if tag not in self.void:
                    self.depth -= 1
            elif tag in {"p", "div", "article", "section", "li", "h1", "h2", "h3", "h4", "h5", "h6"}:
                self.parts.append("\n\n")
        def handle_data(self, data):
            if not self.depth:
                self.parts.append(data)
    parser = ReadableHTML()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    text = re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()
    if not text:
        raise SystemExit("HTML contains no readable text.")
else:
    text = path.read_text(encoding="utf-8", errors="replace")

print(text)
PY
    )

    local PAGE_TITLE="$CUSTOM_TITLE"
    if [ -z "$PAGE_TITLE" ]; then
        # Erste Markdown-Überschrift, danach erste sinnvolle Textzeile.
        PAGE_TITLE=$(printf '%s\n' "$SOURCE_TEXT" | sed -n -E 's/^#[[:space:]]+//p' | head -1)
        if [ -z "$PAGE_TITLE" ]; then
            PAGE_TITLE=$(printf '%s\n' "$SOURCE_TEXT" | sed '/^[[:space:]]*$/d' | head -1 | cut -c1-200)
        fi
        PAGE_TITLE="${PAGE_TITLE:-$SOURCE_BASENAME}"
    fi

    # Entfernt Navigation/Menü-Reste und repariert durch Zeilenumbrüche
    # zerrissene Markdown-URLs, damit die Seite menschenlesbar wird.
    local CLEANED_TEXT
    CLEANED_TEXT=$("$PYTHON" -c '
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "backend"))
from services.wiki import clean_ingest_content
text = sys.stdin.read()
print(clean_ingest_content(text, sys.argv[2]))
' "${PROJECT_ROOT:-$PWD}" "$PAGE_TITLE" <<< "$SOURCE_TEXT" 2>/dev/null)

    if [ -n "$CLEANED_TEXT" ]; then
        SOURCE_TEXT="$CLEANED_TEXT"
        # Bereinigten Text temporär speichern, damit das Template ihn nutzt
        printf '%s\n' "$SOURCE_TEXT" > "$SOURCE_FILE.clean"
    fi

    local PAGE_SLUG=$(slugify "$PAGE_TITLE")
    local PAGE_FILE="$WIKI_DIR/${PAGE_SLUG}.md"

    if [ -f "$PAGE_FILE" ]; then
        echo -e "${YELLOW}[WARN] Seite '${PAGE_SLUG}.md' existiert bereits. Aktualisiere...${NC}"
        local MODE="update"
    else
        local MODE="create"
    fi

    local SUMMARY=""
    if llm_available; then
        echo -e "${YELLOW}[AI] Generiere Zusammenfassung via $LLM_BACKEND...${NC}"
        local INGEST_PROMPT="Write a concise, factual summary in the source language, at most five sentences. Preserve names, numbers, dates, qualifications, and uncertainty. Separate facts from interpretation; invent nothing. Return only summary prose, without tags or citations. The system writes source metadata, a distinct final Sources section, and UTC timestamps."
        SUMMARY=$(llm_summarize "$SOURCE_TEXT" "$PAGE_TITLE" "$INGEST_PROMPT")
        case "$SUMMARY" in
            *_Zusammenfassung\ nicht\ verfügbar*|*_Zusammenfassung\ via*|*_Kein\ LLM\ Backend*)
                SUMMARY=$(printf '%s\n' "$SOURCE_TEXT" | extractive_summary)
                ;;
        esac
        if [ -z "${SUMMARY//[[:space:]]/}" ]; then
            SUMMARY=$(printf '%s\n' "$SOURCE_TEXT" | extractive_summary)
        fi
        echo -e "${GREEN}[OK] Zusammenfassung erstellt${NC}"
    else
        echo -e "${YELLOW}[WARN] Kein LLM-Backend verfügbar – verwende Rohtext als Basis${NC}"
        SUMMARY=$(printf '%s\n' "$SOURCE_TEXT" | extractive_summary)
    fi

    if [ -z "${SUGGESTED_TAGS:-}" ]; then
        SUGGESTED_TAGS=$("$PYTHON" -c '
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "backend"))
from services.tags import auto_generate_tags_for_content
tags = auto_generate_tags_for_content(sys.stdin.read(), title=sys.argv[3], wiki=sys.argv[2], max_tags=5)
print(",".join(tags))
' "${PROJECT_ROOT:-$PWD}" "$WIKI_NAME" "$PAGE_TITLE" <<< "$SOURCE_TEXT" 2>/dev/null || true)
    fi

    local TAGS_LINE="tags: []"
    if [ -n "${SUGGESTED_TAGS:-}" ]; then
        local TAGS_ARRAY
        IFS=',' read -ra TAGS_ARRAY <<< "$SUGGESTED_TAGS"
        local FORMATTED=""
        for tag in "${TAGS_ARRAY[@]}"; do
            local t
            t=$(echo "$tag" | xargs)
            if [ -n "$FORMATTED" ]; then
                FORMATTED+=", "
            fi
            FORMATTED+="\"$t\""
        done
        TAGS_LINE="tags: [$FORMATTED]"
        echo -e "${GREEN}[TAG] Tags aus Inhaltsanalyse übernommen: [$FORMATTED]${NC}"
    fi

    # Hinweis: "Original-Inhalt" nutzt den bereinigten Text (SOURCE_TEXT),
    # nicht die ungefilterte Quelldatei, damit Navigation/Scrape-Artefakte
    # und zerrissene URLs entfernt sind.
    local YAML_TITLE
    YAML_TITLE=$("$PYTHON" -c 'import json,sys; print(json.dumps(sys.argv[1], ensure_ascii=False))' "$PAGE_TITLE")
    local YAML_SOURCE_TITLE YAML_SOURCE_RESOURCE YAML_DESCRIPTION INGESTED_AT SOURCE_FOOTER SOURCES_YAML
    YAML_SOURCE_TITLE=$("$PYTHON" -c 'import json,sys; print(json.dumps(sys.argv[1], ensure_ascii=False))' "$SOURCE_TITLE")
    YAML_SOURCE_RESOURCE=$("$PYTHON" -c 'import json,sys; print(json.dumps(sys.argv[1], ensure_ascii=False))' "$SOURCE_RESOURCE")
    YAML_DESCRIPTION=$("$PYTHON" -c 'import json,re,sys; text=re.sub(r"[`*_#>]", "", re.sub(r"\s+", " ", sys.argv[1])).strip(); text=re.split(r"(?<=[.!?])\s+", text)[0][:240] or ("Ingested source: " + sys.argv[2]); print(json.dumps(text, ensure_ascii=False))' "$SUMMARY" "$SOURCE_TITLE")
    INGESTED_AT=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
mapfile -t _SOURCE_RENDERED < <("$PYTHON" - "$SOURCE_TITLE" "$SOURCE_RESOURCE" "$INGESTED_AT" "${INGEST_SOURCES_JSON:-}" "${LLMWIKI_BASE_PATH:-/LLMWikiNG}" <<'PY'
import base64
import hashlib
import html
import json
import sys
from urllib.parse import quote
import yaml

title, resource, timestamp, supplied, base_path = sys.argv[1:]
try:
    sources = json.loads(supplied) if supplied else []
except json.JSONDecodeError:
    sources = []
if not isinstance(sources, list) or not sources:
    sources = [{"title": title, "resource": resource}]
normalized = []
seen = set()
for source in sources:
    if isinstance(source, str):
        source = {"resource": source}
    if not isinstance(source, dict) or not isinstance(source.get("resource"), str):
        continue
    item = dict(source)
    item["resource"] = item["resource"].replace("\n", " ").strip()
    if not item["resource"] or item["resource"] in seen:
        continue
    seen.add(item["resource"])
    item.setdefault("id", "source-" + hashlib.sha256(item["resource"].encode()).hexdigest()[:12])
    item.setdefault("title", item["resource"])
    normalized.append(item)
if not normalized:
    raise SystemExit("No valid source resources provided")
yaml_sources = yaml.safe_dump(normalized, allow_unicode=True, sort_keys=False).rstrip().splitlines()
footer = [f"- Ingested at (UTC): {timestamp}"]
http_safe = "/:?&=#%+@;$,!~*'-._"
raw_safe = "/:%@+$,!~*'-._"
for item in normalized:
    label = html.escape(str(item["title"]).replace("\n", " ").strip(), quote=False)
    label = label.replace("[", r"\[").replace("]", r"\]")
    uri = item["resource"]
    if uri.startswith(("http://", "https://")):
        footer.append(f"- [{label}]({quote(uri, safe=http_safe)})")
    elif uri.startswith("/raw/"):
        footer.append(f"- [{label}]({base_path.rstrip('/')}{quote(uri, safe=raw_safe)})")
    else:
        footer.append(f"- {label} — `{uri.replace('`', '')}`")
print(base64.b64encode("\n".join("  " + line for line in yaml_sources).encode()).decode())
print(base64.b64encode("\n".join(footer).encode()).decode())
PY
)
    SOURCES_YAML=$(printf '%s' "${_SOURCE_RENDERED[0]:-}" | base64 -d)
    SOURCE_FOOTER=$(printf '%s' "${_SOURCE_RENDERED[1]:-}" | base64 -d)
    cat > "$PAGE_FILE" <<-PAGEEOF
---
type: Concept
title: $YAML_TITLE
description: $YAML_DESCRIPTION
resource: $YAML_SOURCE_RESOURCE
$TAGS_LINE
timestamp: $INGESTED_AT
ingested_at: $INGESTED_AT
generated:
  by: llmwiking/ingest
  at: $INGESTED_AT
status: stable
sources:
$SOURCES_YAML
---

# $PAGE_TITLE

## Zusammenfassung

$(if [ -n "$SUMMARY" ]; then echo "$SUMMARY"; else echo "_Keine Zusammenfassung erstellt._"; fi)

---

## Inhalt

$(printf '%s\n' "$SOURCE_TEXT")

---

## Querverweise

- Siehe auch: [Index](/index.md)

---

## Sources

$SOURCE_FOOTER

PAGEEOF

    echo -e "${GREEN}[OK] ${MODE} Seite: $PAGE_FILE${NC}"

    [ -f "$SOURCE_FILE.clean" ] && rm -f "$SOURCE_FILE.clean"

    update_index

    append_log "ingest" "$PAGE_TITLE" "Quelle: $SOURCE_BASENAME → ${PAGE_SLUG}.md"

    sync_wiki

    echo ""
    echo -e "${GREEN}[OK] Ingest abgeschlossen: '$PAGE_TITLE'${NC}"
    echo "   • Rohquelle: $RAW_PATH"
    echo "   • Wiki-Seite: $PAGE_FILE"
    echo "   • Export möglich via: $0 export ${PAGE_SLUG}.md"
}

lint_wiki() {
    echo -e "${BLUE}╔══════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║   [SEARCH] Wiki-Gesundheitscheck (Lint)    ║${NC}"
    echo -e "${BLUE}╚══════════════════════════════════════╝${NC}"
    echo ""

    local issues=0

    echo -e "${YELLOW}[DOC] Orphan-Seiten (keine eingehenden Links):${NC}"
    while IFS= read -r page; do
        local pagename=$(basename "$page")
        local rel_page=$(realpath --relative-to="$WIKI_DIR" "$page")
        local page_slug="${rel_page%.*}"
        [[ "$pagename" == "index.md" || "$pagename" == "log.md" || "$pagename" == "ingestlater.md" ]] && continue

        local backlinks=$(rg -l "\]\((/|\./|\.\./)?${page_slug}(\.md)?\)" "$WIKI_DIR" 2>/dev/null \
            | grep -v "$rel_page" || true)
        if [ -z "$backlinks" ]; then
            echo -e "   ${RED}[WARN] $rel_page${NC}"
            issues=$((issues + 1))
        fi
    done < <(find "$WIKI_DIR" -type f -name "*.md" | sort)

    if [ "$issues" -eq 0 ]; then
        echo -e "   ${GREEN}[OK] Keine verwaisten Seiten gefunden${NC}"
    fi

    echo ""
    echo -e "${YELLOW}[LINK] Erwähnte aber fehlende Seiten:${NC}"
    local missing=0
    local missing_list=$("$PYTHON" -c '
import os, re
from pathlib import Path
wiki_dir = Path("wiki")
all_files = set()
for f in wiki_dir.rglob("*.md"):
    if f.name not in ("index.md", "log.md", "ingestlater.md"):
        all_files.add(str(f.relative_to(wiki_dir).with_suffix("")).lower().replace("\\", "/").replace(" ", "-").replace("_", "-"))
missing = set()
for f in wiki_dir.rglob("*.md"):
    parent_slug = ""
    rel_parent = f.relative_to(wiki_dir).parent
    if str(rel_parent) != ".":
        parent_slug = str(rel_parent).lower().replace("\\", "/").replace(" ", "-").replace("_", "-")
    content = f.read_text(encoding="utf-8", errors="replace")
    links = re.findall(r"\]\(([^):#\s)]+)\)", content)
    for link in links:
        if link.startswith(("http://", "https://", "mailto:", "#")): continue
        link_path = link.split("#")[0]
        if link_path.endswith(".md"): link_path = link_path[:-3]
        if not link_path or link_path in ("index", "log", "ingestlater"): continue
        resolved = f"{parent_slug}/{link_path}" if (not link_path.startswith("/") and parent_slug) else link_path.lstrip("/")
        resolved = os.path.normpath(resolved).lower().replace("\\", "/").replace(" ", "-").replace("_", "-")
        if resolved not in all_files:
            missing.add(resolved)
for m in sorted(missing): print(m)
' 2>/dev/null)

    if [ -n "$missing_list" ]; then
        while IFS= read -r ref; do
            [ -z "$ref" ] && continue
            echo -e "   ${YELLOW}[LINK] [$ref] – erwähnt, aber keine Seite vorhanden${NC}"
            missing=$((missing + 1))
        done <<< "$missing_list"
    fi

    if [ "$missing" -eq 0 ]; then
        echo -e "   ${GREEN}[OK] Alle verlinkten Seiten existieren${NC}"
    fi

    echo ""
    echo -e "${YELLOW}[STATS] Statistik:${NC}"
    local total_files=$(find "$WIKI_DIR" -type f -name "*.md" \
        ! -name "index.md" ! -name "log.md" ! -name "ingestlater.md" | wc -l)
    local raw_files=$(find "$RAW_DIR" -type f 2>/dev/null | wc -l)
    local total_words=$(find "$WIKI_DIR" -type f -name "*.md" \
        -exec wc -w {} + 2>/dev/null | tail -1 | awk '{print $1}')

    echo "   • Wiki-Seiten: $total_files"
    echo "   • Rohquellen:  $raw_files"
    echo "   • Gesamtwörter: ${total_words:-0}"
    echo "   • Gefundene Probleme: $issues"

    echo ""
    echo -e "${YELLOW}[FAST] Matrix-Index:${NC}"
    local matrix_shards=$(ls "$SCRIPT_DIR/data/matrix/"*_shard_*.db 2>/dev/null | wc -l)
    if [ "$matrix_shards" -gt 0 ]; then
        echo -e "   ${GREEN}[OK] Matrix-Index aktiv ($matrix_shards Shards)${NC}"
    else
        echo -e "   ${YELLOW}[WARN] Matrix-Index nicht aufgebaut – 'wiki.sh matrix-rebuild'${NC}"
        issues=$((issues + 1))
    fi

    echo ""
    if [ "$issues" -eq 0 ]; then
        echo -e "${GREEN}[OK] Wiki ist gesund! Keine Probleme gefunden.${NC}"
    else
        echo -e "${YELLOW}[WARN] $issues potenzielle(r) Verbesserungspunkt(e) gefunden.${NC}"
    fi

    append_log "lint" "Gesundheitscheck" "$issues Probleme gefunden"
}

status_wiki() {
    echo -e "${BLUE}╔══════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║   [STATS] Wiki-Status                     ║${NC}"
    echo -e "${BLUE}╚══════════════════════════════════════╝${NC}"
    echo ""

    local wiki_pages=$(find "$WIKI_DIR" -maxdepth 1 -name "*.md" \
        ! -name "index.md" ! -name "log.md" | wc -l)
    local raw_sources=$(find "$RAW_DIR" -type f 2>/dev/null | wc -l)
    local exported=$(find "$EXPORT_DIR" -type f 2>/dev/null | wc -l)
    local wiki_words=$(find "$WIKI_DIR" -maxdepth 1 -name "*.md" \
        -exec cat {} + 2>/dev/null | wc -w)

    echo -e "${CYAN}[DIR] Wiki:${NC}"
    echo "   Pfad:    $(realpath "$WIKI_DIR")"
    echo "   Seiten:  $wiki_pages"
    echo "   Wörter:  $wiki_words"
    echo ""
    echo -e "${CYAN}[PKG] Rohquellen (raw/):${NC}"
    echo "   Dateien: $raw_sources"
    echo "   Pfad:    $(realpath "$RAW_DIR")"
    echo ""
    echo -e "${CYAN}[DOC] Exportiert (output_docs/):${NC}"
    echo "   Dateien: $exported"
    echo ""
    echo -e "${CYAN}[CFG]  LLM-Backend:${NC}"
    echo "   Aktuell: $LLM_BACKEND"
    if [ "$LLM_BACKEND" = "ollama" ]; then
        echo "   Modell:  $OLLAMA_MODEL"
        if command -v ollama &>/dev/null; then
            echo "   Status:  $(ollama list 2>/dev/null | head -3 || echo 'nicht erreichbar')"
        fi
    fi
    echo ""
    echo -e "${CYAN}[FAST] Matrix-Suche:${NC}"
    local matrix_shards=$(ls "$SCRIPT_DIR/data/matrix/"*_shard_*.db 2>/dev/null | wc -l)
    if [ "$matrix_shards" -gt 0 ]; then
        echo "   Status: aktiv ($matrix_shards Shards)"
    else
        echo "   Status: Index nicht aufgebaut (wiki.sh matrix-rebuild)"
    fi
    echo ""
    echo -e "${CYAN}  Tools:${NC}"
    for tool in jq ollama agy opencode; do
        if command -v "$tool" &>/dev/null; then
            echo "   [OK] $tool"
        else
            echo "   [ERR] $tool (nicht installiert)"
        fi
    done

    append_log "status" "Wiki-Status abgefragt" "wiki=$wiki_pages, raw=$raw_sources, export=$exported"
}

reset_wiki() {
    echo -e "${RED}╔══════════════════════════════════════════════════════╗${NC}"
    echo -e "${RED}║   [WARN]   WARNUNG: WIKI ZURÜCKSETZEN                     ║${NC}"
    echo -e "${RED}╚══════════════════════════════════════════════════════╝${NC}"
    echo -e "${YELLOW}Dieser Vorgang löscht unwiderruflich all deine Seiten, Rohquellen und Exporte!${NC}"
    
    local bypass_confirm=false
    if [ "${1:-}" = "--yes" ] || [ "${1:-}" = "-y" ] || [ "${1:-}" = "-yes" ]; then
        bypass_confirm=true
    fi
    
    if [ "$bypass_confirm" = false ]; then
        echo -n "Bestätige das Zurücksetzen durch Eingabe von 'RESET': "
        read -r confirm
        if [ "$confirm" != "RESET" ]; then
            echo -e "${YELLOW}[ERR] Vorgang abgebrochen.${NC}"
            return 1
        fi
    fi

    echo -e "${YELLOW}[SYNC] Setze Datenverzeichnisse zurück...${NC}"
    
    rm -rf "$WIKI_DIR"/*
    rm -rf "$RAW_DIR"/*
    rm -rf "$EXPORT_DIR"/*
    
    cat > "$WIKI_DIR/index.md" <<-EOF
---
okf_version: "0.2"
---
# Wiki-Index

> Automatisch gepflegtes Inhaltsverzeichnis.
EOF

    cat > "$WIKI_DIR/log.md" <<-EOF
---
okf_version: "0.2"
---
# Wiki-Aktivitätslogbuch

## $(today)
- **Reset**: Wiki vollständig zurückgesetzt
EOF

    if [ -d "data/matrix" ]; then
        echo -e "${YELLOW}[SYNC] Bereinige Matrix-Suchindex...${NC}"
        rm -f data/matrix/*.db data/matrix/*.db-wal data/matrix/*.db-shm 2>/dev/null || true
    fi

    update_index

    echo -e "${GREEN}[OK] Wiki wurde erfolgreich in den Werkszustand zurückgesetzt!${NC}"
}

show_config() {
    echo -e "${BLUE}╔══════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║   [CFG]  Konfiguration                   ║${NC}"
    echo -e "${BLUE}╚══════════════════════════════════════╝${NC}"
    echo ""
    echo -e "${CYAN}Verzeichnisse:${NC}"
    echo "   WIKI_SLUG:     $WIKI_SLUG"
    echo "   WIKI_DIR:      $WIKI_DIR"
    echo "   RAW_DIR:       $RAW_DIR"
    echo "   EXPORT_DIR:    $EXPORT_DIR"
    echo ""
    echo -e "${CYAN}Matrix-Index:${NC}"
    echo "   DATEN:       data/matrix/"
    echo ""
    echo -e "${CYAN}LLM-Backend:${NC}"
    echo "   LLM_BACKEND:   ${LLM_BACKEND:-ollama}"
    echo "   OLLAMA_MODEL:  ${OLLAMA_MODEL:-llama3.2:3b}"
    echo ""
    echo -e "${CYAN}Umgebungsvariablen überschreiben:${NC}"
    echo "   WIKI_SLUG=mywiki ./wiki.sh ..."
    echo "   ./wiki.sh --wiki mywiki ..."
}

case "${1:-help}" in
    init)
        init_wiki
        ;;
    sync)
        sync_wiki
        ;;
    reindex)
        update_index
        append_log "reindex" "Index neu generiert"
        echo -e "${GREEN}[OK] Index neu aufgebaut.${NC}"
        ;;
    matrix-rebuild|matrix_rebuild)
        echo -e "${YELLOW}[FAST] Baue Matrix-Index (persistente Volltextsuche) auf...${NC}"
        "$PYTHON" scripts/bootstrap_matrix.py --wiki "$WIKI_SLUG"
        echo -e "${GREEN}[OK] Matrix-Index aktualisiert.${NC}"
        ;;
    search)
        search_wiki "${2:-}"
        ;;
    export)
        export_wiki "${2:-}"
        ;;
    list)
        list_wiki
        ;;
    ingest)
        ingest_wiki "${2:-}" "${3:-}" "${4:-}"
        ;;
    lint)
        lint_wiki
        ;;
    status)
        status_wiki
        ;;
    config)
        show_config
        ;;
    reset|--reset)
        reset_wiki "${2:-}"
        ;;
    update)
        if [ -f "./update.sh" ]; then
            exec ./update.sh
        else
            echo -e "${RED}[ERR] update.sh nicht gefunden.${NC}"
            exit 1
        fi
        ;;
    version|--version|-V)
        echo "LLMWikiNG v${VERSION}"
        ;;
    help|--help|-h|"")
        show_help
        ;;
    *)
        echo -e "${RED}[ERR] Unbekannter Befehl: $1${NC}"
        echo ""
        show_help
        exit 1
        ;;
esac
