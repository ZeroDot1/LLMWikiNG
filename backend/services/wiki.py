# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Wiki-Dateisystem-Operationen und Helfer (Multi-Wiki-fähig).

Portiert aus llmWiki.py. Alle Funktionen akzeptieren einen optionalen `wiki`-Namen
(Default "main") und operieren auf dem entsprechenden Verzeichnis wiki_path(wiki).
"""

import asyncio
import threading
import time

from services.async_utils import run_blocking
import os
import re
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from core.config import WIKI_DIR, RAW_DIR, EXPORT_DIR, PROJECT_ROOT, wiki_path
from services.cache import get_cache

SYSTEM_PAGES = ("index", "log", "ingestlater")
_STATS_CACHE_TTL_SECONDS = 30.0
_stats_cache_lock = threading.RLock()
_stats_cache: dict[tuple[str, Path], tuple[float, dict[str, int]]] = {}
_global_storage_cache: tuple[float, Path, int, Path, int, dict[str, int]] | None = None


def invalidate_wiki_storage_stats(wiki: str | None = None) -> None:
    """Invalidate cached page and storage counts after filesystem mutations."""
    global _global_storage_cache
    with _stats_cache_lock:
        if wiki is None:
            _stats_cache.clear()
        else:
            for key in [key for key in _stats_cache if key[0] == wiki]:
                _stats_cache.pop(key, None)
        _global_storage_cache = None

CHUNK_THRESHOLD = 6000
CHUNK_MIN = 2000


def _resolve_ingest_path(filepath: str | Path) -> Path:
    """Resolve an ingest source and keep it within the project directory."""
    path = Path(filepath).resolve()
    project_root = PROJECT_ROOT.resolve()
    if not path.is_relative_to(project_root):
        raise ValueError("Ingest-Pfad außerhalb des Projekt-Verzeichnisses verboten")
    if not path.is_file():
        raise FileNotFoundError(f"Ingest-Datei nicht gefunden: {path}")
    return path


def chunk_content(
    text: str,
    title: str,
    max_chars: int = 8000,
    min_chunk: int = 2000,
) -> list[tuple[str, str]]:
    """Zerlegt großen Text in mehrere Blöcke.

    Teilt an Absatzgrenzen (doppelter Zeilenumbruch). Absätze, die allein
    größer als ``max_chars`` sind, werden zusätzlich an Wortgrenzen geteilt.
    ``min_chunk`` bleibt für Aufrufer kompatibel; das Größenlimit hat Vorrang.

    Args:
        text:      Der vollständige Text.
        title:     Basis-Titel für die Benennung.
        max_chars: Maximale Zeichenzahl pro Chunk.
        min_chunk: Mindestgröße eines Chunks (sonst wird er mit dem vorigen
                   zusammengelegt).

    Returns:
        Liste von (Titel, Inhalt)-Tupeln.
    """
    max_chars = max(1, int(max_chars))
    if len(text) <= max_chars:
        return [(title, text)]

    paragraphs = re.split(r"\n\n+", text)
    bounded_paragraphs: list[str] = []
    for paragraph in paragraphs:
        remaining = paragraph.strip()
        while len(remaining) > max_chars:
            split_at = remaining.rfind(" ", 0, max_chars + 1)
            if split_at <= 0:
                split_at = max_chars
            bounded_paragraphs.append(remaining[:split_at].strip())
            remaining = remaining[split_at:].strip()
        if remaining:
            bounded_paragraphs.append(remaining)

    chunks: list[tuple[str, str]] = []
    current_lines: list[str] = []
    current_len = 0
    chunk_num = 1

    for para in bounded_paragraphs:
        para = para.strip()
        if not para:
            continue
        para_len = len(para)

        separator_len = 2 if current_lines else 0
        if current_lines and current_len + separator_len + para_len > max_chars:
            chunk_title = f"{title} – Teil {chunk_num}" if len(chunks) > 0 or chunk_num > 1 else title
            chunks.append((chunk_title, "\n\n".join(current_lines)))
            current_lines = [para]
            current_len = para_len
            chunk_num += 1
        else:
            current_lines.append(para)
            current_len += separator_len + para_len

    if current_lines:
        chunk_title = f"{title} – Teil {chunk_num}" if (chunk_num > 1 or len(chunks) > 0) else title
        chunks.append((chunk_title, "\n\n".join(current_lines)))

    return chunks


def suggest_tags_from_content(
    content: str,
    wiki: str = "main",
    max_tags: int = 5,
) -> list[str]:
    """Schlägt Tags basierend auf Inhaltsanalyse vor.

    Sucht nach häufigen Wörtern und gleicht sie mit vorhandenen Tags ab.

    Args:
        content: Der Textinhalt.
        wiki:    Wiki-Slug.
        max_tags: Maximale Anzahl Vorschläge.

    Returns:
        Liste von Tag-Vorschlägen.
    """
    from services.tags import get_tag_cloud

    tag_cloud = get_tag_cloud(wiki)
    if not tag_cloud:
        return []

    words = re.findall(r"[a-zA-ZäöüßÄÖÜ][a-zA-ZäöüßÄÖÜ-]{2,}", content.lower())
    word_counts: dict[str, int] = {}
    for w in words:
        word_counts[w] = word_counts.get(w, 0) + 1

    scored: list[tuple[int, str]] = []
    for entry in tag_cloud:
        tag = entry["tag"]
        if tag.lower() in word_counts:
            scored.append((word_counts[tag.lower()], tag))

    scored.sort(key=lambda x: -x[0])
    return [t for _, t in scored[:max_tags]]


def clean_ingest_content(text: str, title: str = "") -> str:
    """Bereinigt rohen Ingest-Text (Web-Scrapes, Paste, Blog-Exports) für
    menschenlesbare Wiki-Seiten.

    Entfernt typische Scrape-Artefakte und repariert häufige Markdown-Fehler:

    * Navigation/Menü-Reste (``Direkt zum Hauptbereich``, ``Suchen``,
      ``Mehr…``, Blog-Menüs, "Dieses Blog durchsuchen")
    * Kaputte URLs durch Zeilenumbrüche in Markdown-Links
      (``https://der-\\nhoerold.blogspot.com/`` → ``https://der-hoerold.blogspot.com/``)
    * Doppelte Überschriften (wenn die erste H1 == Seitentitel)
    * Überflüssige Leerzeilen-Häufungen

    Args:
        text:  Der rohe Quelltext (Markdown oder Plaintext).
        title: Optionaler Seitentitel, dessen Duplikat-Überschrift entfernt wird.

    Returns:
        Bereinigter Markdown-Text.
    """
    if not text:
        return text

    lines = text.splitlines()
    cleaned: list[str] = []
    skipped_menu = False

    for line in lines:
        stripped = line.strip()

        if stripped in (
            "Direkt zum Hauptbereich",
            "Suchen",
            "Mehr…",
            "Mehr...",
            "Dieses Blog durchsuchen",
            "Startseite",
            "Impressum, Haftungsauschluss und Datenschutz",
            "Post a Comment",
            "Kommentar verfassen",
            "Kommentare",
            "Links zu diesem Post",
            "Per E-Mail versenden",
            "Diesem Blog folgen",
            "Blog-Archiv",
            "Home",
        ):
            continue
        if stripped.startswith("Suchen") or stripped.startswith("Mehr") or stripped.startswith("Labels:"):
            continue
        if re.match(r"^[\*\-]\s*\[(?:Startseite|Neuer Blog|Hörspiele|Hörbücher|Podcasts|Impressum|Home)[^\]]*\]\(https?://", stripped):
            continue
        if re.match(r"^#{1,4}\s*(?:Dieses Blog durchsuchen|Blog-Archiv|Labels|Kommentare|Links zu diesem Post)\s*$", stripped):
            continue
        if re.match(r"^#\s*\[\s*[^]]*\]\s*\(https?://", stripped):
            continue
        if re.match(r"^(?:Auf Facebook|Auf Twitter|Auf Pinterest) teilen", stripped):
            continue

        cleaned.append(line)

    text = "\n".join(cleaned)

    # --- Kaputte URLs durch Zeilenumbrüche reparieren ----------------------
    # Markdown-Links: [text](url\nmit umbruch) -> [text](urlmitumbruch)
    text = re.sub(
        r"\]\((\s*https?://[^\n]*?)\n\s*([^\n]*?)\)",
        lambda m: f"]({m.group(1).strip()}{m.group(2).strip()})",
        text,
    )
    # Nackte URLs mit Umbruch: https://der-\nhoerold... -> https://der-hoerold...
    text = re.sub(
        r"(https?://[^\s)\]]*?)\n\s*([^\s)\]]+)",
        lambda m: f"{m.group(1).rstrip('-_')}{m.group(2)}",
        text,
    )

    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text.endswith("\n"):
        text += "\n"

    return text


async def run_ingest_async(
    filepath: str | Path,
    *,
    title: str | None = None,
    timeout: int = 120,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Führt `wiki.sh ingest` asynchron aus, ohne den Event-Loop zu blockieren.

    Blockierende Dateisystem- und Prozessaufrufe laufen via ``run_blocking``
    in einen Worker-Thread ausgelagert, sodass die asyncio-Event-Loop während
    des (potenziell langsamen) Ingest-Prozesses frei bleibt und weitere
    Requests bedienen kann.

    Args:
        filepath: Pfad zur zu ingestierenden Datei.
        title:    Optionale Überschrift (``--title``).
        timeout:  Timeout in Sekunden für den Subprozess.
        env:      Optionale Umgebungsvariablen (kopiert + ergänzt).

    Returns:
        Das ``subprocess.CompletedProcess``-Ergebnis.
    """
    path = await run_blocking(_resolve_ingest_path, filepath)

    cmd = ["./wiki.sh", "ingest", str(path)]
    if title:
        safe_title = re.sub(r"[\x00-\x1f\x7f]", "", title)[:200]
        cmd += ["--title", safe_title]
    # Never mutate a caller-owned environment mapping across concurrent ingests.
    run_env = dict(env) if env is not None else os.environ.copy()
    run_env["PROJECT_ROOT"] = str(PROJECT_ROOT)
    result = await run_blocking(
        subprocess.run,
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=str(PROJECT_ROOT),
        env=run_env,
    )
    if result.returncode == 0:
        await run_blocking(invalidate_wiki_storage_stats)
    return result


async def run_sync_async(wiki: str, force: bool = False) -> dict:
    """Run wiki synchronization without blocking the event loop."""
    from core.config import load_app_config
    from services.sync import do_matrix_sync_async, do_sync_async, get_runtime_matrix_indexer

    cfg = await run_blocking(load_app_config)
    result: dict
    if cfg.get("enable_matrix", True):
        shared_indexer = get_runtime_matrix_indexer()
        if shared_indexer is not None:
            result = await do_matrix_sync_async(wiki, force=force, matrix_indexer=shared_indexer)
        else:
            try:
                from services.matrix_indexer import MatrixIndexer
                indexer = MatrixIndexer()
                await indexer.start()
                try:
                    result = await do_matrix_sync_async(wiki, force=force, matrix_indexer=indexer)
                finally:
                    await indexer.stop()
            except Exception:
                result = await do_sync_async(wiki, force=force)
    else:
        result = await do_sync_async(wiki, force=force)

    await run_blocking(invalidate_wiki_storage_stats, wiki)
    return result



def slugify_path(value: str) -> str:
    """Normalisiert einen Dateinamen/Slug zu Kleinbuchstaben mit Bindestrichen."""
    slug = value.lower().replace("\\", "/").replace(" ", "-").replace("_", "-")
    slug = re.sub(r"\.md$", "", slug)
    return slug


def slugify_german(value: str) -> str:
    """Deutsche Slugification für Redirects (ä->ae, ü->ue, ß->ss)."""
    slug = value.lower()
    slug = slug.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    slug = re.sub(r"[^a-z0-9]", "-", slug)
    slug = re.sub(r"-+", "-", slug).strip("-")
    return slug


def extract_links_from_content(content: str, source_path: str = "", *, bundle_root=None) -> list[str]:
    """Extract normalized application slugs for in-bundle concept links."""
    paths = extract_link_paths_from_content(content, source_path, bundle_root=bundle_root)
    slugs: list[str] = []
    for clean in paths:
        clean = re.sub(r"\.md$", "", clean, flags=re.IGNORECASE)
        slugs.append(clean.lower().replace(" ", "-").replace("_", "-"))
    return slugs


def extract_link_paths_from_content(content: str, source_path: str = "", *, bundle_root=None) -> list[str]:
    """Extract resolved bundle-relative Markdown destinations, preserving case."""
    from services.okf import resolve_bundle_reference

    try:
        from services.okf import load_okf_frontmatter
        body = load_okf_frontmatter(content).content
    except Exception:
        body = content
    body = strip_markdown_code(body)
    definitions = {}
    for match in re.finditer(r"(?im)^ {0,3}\[([^\]]+)\]:\s*(?:<([^>\n]+)>|(\S+))", body):
        definitions[match.group(1).strip().casefold()] = match.group(2) or match.group(3)
    body_without_definitions = re.sub(r"(?im)^ {0,3}\[[^\]]+\]:\s*(?:<[^>\n]+>|\S+)(?:\s+.*)?$", "", body)
    raw_links = []
    for match in re.finditer(
        r"(?<!!)\[[^\]]*\]\(\s*(?:<([^>]+)>|([^\s)]+))",
        body_without_definitions,
    ):
        target = match.group(1) or match.group(2)
        if target:
            raw_links.append(target)
    for match in re.finditer(r"(?<!!)\[([^\]]+)\](?:\[([^\]]*)\])?", body_without_definitions):
        label = (match.group(2) or match.group(1)).strip().casefold()
        if label in definitions:
            raw_links.append(definitions[label])
    for target in re.findall(r"(?<!\[)\[\[([^\]|]+)(?:\|[^\]]*)?\]\](?!\])", body):
        target = target.strip()
        path_part, separator, fragment = target.partition("#")
        if path_part and not Path(path_part).suffix:
            path_part += ".md"
        raw_links.append(path_part + (separator + fragment if separator else ""))

    paths: list[str] = []
    for link in raw_links:
        clean = resolve_bundle_reference(link, source_path, bundle_root=bundle_root)
        if not clean:
            continue
        paths.append(clean)
    return paths


def strip_markdown_code(text: str, *, strip_inline: bool = True) -> str:
    """Remove fenced code and optionally inline code before prose/link analysis.

    A closing fence must use the same marker and at least as many characters
    as its opener. Keeping this parser shared prevents lint, graph, and page
    navigation from interpreting source examples as live wiki links.
    """
    cleaned_lines: list[str] = []
    fence_char: str | None = None
    fence_size = 0
    for line in text.splitlines(keepends=True):
        if fence_char is not None:
            closing = re.match(r"^ {0,3}(`{3,}|~{3,})[ \t]*(?:\r?\n)?$", line)
            if closing and closing.group(1)[0] == fence_char and len(closing.group(1)) >= fence_size:
                fence_char = None
                fence_size = 0
            continue

        opening = re.match(r"^ {0,3}(`{3,}|~{3,})(.*?)(?:\r?\n)?$", line)
        if opening:
            marker, info = opening.groups()
            if marker[0] != "`" or "`" not in info:
                fence_char = marker[0]
                fence_size = len(marker)
                continue
        cleaned_lines.append(line)

    cleaned = "".join(cleaned_lines)
    if strip_inline:
        cleaned = re.sub(
            r"(?<!`)(?P<fence>`+)(?!`)[^\n]*?(?<!`)(?P=fence)(?!`)",
            "",
            cleaned,
        )
    return cleaned


def get_all_wiki_pages(wiki: str = "main") -> list[dict]:
    """Listet alle Markdown-Seiten im Wiki auf (ohne System-Seiten).

    Ergebnis wird in-memory gecached und bei Datei-Änderungen automatisch
    invalidiert (mtime-basierter Fingerabdruck des Wiki-Verzeichnisses).
    """
    root = wiki_path(wiki)
    cache = get_cache()
    cache_key = f"pages:{wiki}"

    return cache.get_or_compute(
        cache_key, root, lambda: _get_all_wiki_pages_uncached(wiki)
    )


def scan_wiki_pages(
    wiki: str = "main",
    *,
    on_page_content: Callable[[dict, str], None] | None = None,
    include_non_concepts: bool = False,
) -> list[dict]:
    """Scan OKF concepts, optionally including invalid Markdown for linting."""
    return _get_all_wiki_pages_uncached(
        wiki,
        on_page_content=on_page_content,
        include_non_concepts=include_non_concepts,
    )


def _read_frontmatter_preview(path: Path, preview_chars: int = 16_384) -> tuple[dict, str]:
    """Read only concept metadata and a bounded body preview for page catalogs."""
    with path.open("r", encoding="utf-8", errors="replace") as stream:
        first_line = stream.readline()
        if first_line.rstrip("\r\n") != "---":
            return {}, first_line + stream.read(max(0, preview_chars - len(first_line)))

        frontmatter_lines = [first_line]
        for line in stream:
            frontmatter_lines.append(line)
            if line.rstrip("\r\n") == "---":
                break
        metadata_text = "".join(frontmatter_lines)
        metadata_match = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", metadata_text, re.DOTALL)
        metadata = _yaml_minimal(metadata_match.group(1)) if metadata_match else {}
        description = metadata.get("description", "") if isinstance(metadata, dict) else ""
        needs_body_preview = (
            not metadata.get("title")
            or not description
            or _is_import_boilerplate(str(description))
        ) if isinstance(metadata, dict) else True
        preview = metadata_text
        if needs_body_preview:
            preview += stream.read(preview_chars)
        return metadata, preview


def _get_all_wiki_pages_uncached(
    wiki: str = "main",
    *,
    on_page_content: Callable[[dict, str], None] | None = None,
    include_non_concepts: bool = False,
) -> list[dict]:
    """Interne Funktion – liest alle Wiki-Seiten ohne Cache."""
    root = wiki_path(wiki)
    pages: list[dict] = []
    if not root.exists():
        return pages
    from core.paths import is_safe_bundle_file

    for f in sorted(root.rglob("*.md")):
        if not is_safe_bundle_file(f, root):
            continue
        if f.stem in SYSTEM_PAGES:
            continue
        rel_path = f.relative_to(root)
        if any(p.startswith(".") for p in rel_path.parts):
            continue
        slug = str(rel_path.with_suffix("")).lower().replace("\\", "/").replace(" ", "-").replace("_", "-")

        content = (
            f.read_text(encoding="utf-8", errors="replace")
            if on_page_content is not None
            else None
        )
        try:
            mtime = f.stat().st_mtime
        except OSError:
            mtime = 0.0
        if content is None:
            fm, content_preview = _read_frontmatter_preview(f)
            content_for_summary = content_preview
        else:
            try:
                from services.okf import load_okf_frontmatter
                fm = dict(load_okf_frontmatter(content).metadata)
            except Exception:
                fm = {}
            content_for_summary = content

        if not isinstance(fm, dict):
            fm = {}
        raw_type = fm.get("type")
        is_concept = isinstance(raw_type, str) and bool(raw_type.strip())
        if not is_concept and not include_non_concepts:
            continue

        title_match = re.search(r"^#\s+(.+)$", content_for_summary, re.MULTILINE)
        title = title_match.group(1) if title_match else f.stem.replace("-", " ").title()
        desc = ""
        page_type = "concept"
        if is_concept:
            page_type = raw_type.lower()
            desc = fm.get("description", "")
            title = fm.get("title", title)

        if not desc or _is_import_boilerplate(str(desc)):
            desc = _markdown_summary(content_for_summary, title)

        page = {
            "slug": slug,
            "concept_id": rel_path.with_suffix("").as_posix(),
            "name": slug,
            "title": title,
            "desc": desc,
            "filename": f.name,
            "path": str(f.relative_to(PROJECT_ROOT)),
            "bundle_path": rel_path.as_posix(),
            "type": page_type,
            "wiki": wiki,
            "mtime": mtime,
        }
        pages.append(page)
        if on_page_content is not None:
            assert content is not None
            on_page_content(page, content)
    return pages


def _is_import_boilerplate(description: str) -> bool:
    """Detect importer-generated metadata that is not useful to a reader."""
    return bool(re.match(
        r"\s*(?:ingested source from|imported source from|source file:|imported from:?)\b",
        description,
        re.IGNORECASE,
    ))


def _markdown_summary(content: str, fallback: str, limit: int = 200) -> str:
    """Extract a readable first prose paragraph for indexes and navigation."""
    body = re.sub(r"\A---\s*\n.*?\n---\s*", "", content, count=1, flags=re.DOTALL)
    paragraphs = re.split(r"\n\s*\n", body)
    for paragraph in paragraphs:
        lines = [line.strip() for line in paragraph.splitlines() if line.strip()]
        if not lines or any(line.startswith(("#", "```", "~~~", "|", "<")) for line in lines):
            continue
        text = " ".join(lines)
        text = re.sub(r"!?(\[([^\]]*)\])\([^)]*\)", r"\2", text)
        text = re.sub(r"[`*_~]", "", text)
        text = re.sub(r"\s+", " ", text).strip(" >-\t")
        if not text or _is_import_boilerplate(text):
            continue
        if len(text) > limit:
            clipped = text[:limit].rsplit(" ", 1)[0].rstrip(".,;:")
            return f"{clipped}…"
        return text
    return fallback


def _yaml_minimal(text: str) -> dict:
    """Parse OKF frontmatter with the shared YAML 1.2 consumer rules."""
    try:
        from services.okf import load_okf_yaml
        data = load_okf_yaml(text)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_wiki_stats(wiki: str = "main") -> dict:
    """Ermittelt Wiki-Statistiken isoliert pro Wiki."""
    root = wiki_path(wiki)
    cache_key = (wiki, root.resolve())
    now = time.monotonic()
    with _stats_cache_lock:
        cached = _stats_cache.get(cache_key)
        if cached and now - cached[0] < _STATS_CACHE_TTL_SECONDS:
            return dict(cached[1])

    page_count = 0
    word_count = 0
    raw_count = 0
    export_count = 0

    if root.exists():
        for f in root.rglob("*.md"):
            if f.stem in SYSTEM_PAGES:
                continue
            if any(p.startswith(".") for p in f.relative_to(root).parts):
                continue
            page_count += 1
            # Keep the same whitespace tokenization as str.split() without
            # materializing the entire page and a second list of all words.
            with f.open("r", encoding="utf-8", errors="replace") as stream:
                word_count += sum(len(line.split()) for line in stream)

    wiki_raw_dir = RAW_DIR / wiki
    if wiki_raw_dir.exists():
        raw_count = sum(1 for _ in wiki_raw_dir.rglob("*") if _.is_file() and not _.name.startswith("."))

    wiki_export_dir = EXPORT_DIR / wiki
    if wiki_export_dir.exists():
        export_count = sum(1 for _ in wiki_export_dir.rglob("*") if _.is_file() and not _.name.startswith("."))

    stats = {
        "page_count": page_count,
        "word_count": word_count,
        "raw_count": raw_count,
        "export_count": export_count,
    }
    with _stats_cache_lock:
        _stats_cache[cache_key] = (time.monotonic(), stats)
    return dict(stats)


def get_global_storage_counts() -> dict[str, int]:
    """Zählt alle eindeutigen Roh- und Exportdateien über alle Wikis hinweg (ohne Doppelzählung)."""
    global _global_storage_cache
    now = time.monotonic()
    try:
        raw_mtime = RAW_DIR.stat().st_mtime_ns
    except OSError:
        raw_mtime = -1
    try:
        export_mtime = EXPORT_DIR.stat().st_mtime_ns
    except OSError:
        export_mtime = -1
    with _stats_cache_lock:
        cached = _global_storage_cache
        if (cached and now - cached[0] < _STATS_CACHE_TTL_SECONDS
                and cached[1] == RAW_DIR and cached[2] == raw_mtime
                and cached[3] == EXPORT_DIR and cached[4] == export_mtime):
            return dict(cached[5])

    raw_count = (
        sum(1 for _ in RAW_DIR.rglob("*") if _.is_file() and not _.name.startswith("."))
        if RAW_DIR.exists()
        else 0
    )
    export_count = (
        sum(1 for _ in EXPORT_DIR.rglob("*") if _.is_file() and not _.name.startswith("."))
        if EXPORT_DIR.exists()
        else 0
    )
    counts = {"raw_count": raw_count, "export_count": export_count}
    with _stats_cache_lock:
        _global_storage_cache = (
            time.monotonic(), RAW_DIR, raw_mtime, EXPORT_DIR, export_mtime, counts
        )
    return dict(counts)


def read_wiki_file(filename: str, wiki: str = "main") -> dict | None:
    """Liest eine Wiki-Datei und gibt Inhalt + Metadaten zurück (mit Path-Traversal-Schutz)."""
    from datetime import UTC
    root = wiki_path(wiki, create=False)
    if not root.exists():
        return None
    # Resolve exact OKF concept paths from the catalog before treating a
    # caller-provided identifier as a filesystem path. This preserves the
    # specification's case-sensitive IDs while retaining legacy app slugs.
    requested = filename[:-3] if filename.lower().endswith(".md") else filename
    if not Path(requested).is_absolute() and not any(part in ("", ".", "..") for part in requested.replace("\\", "/").split("/")):
        try:
            for page in get_all_wiki_pages(wiki):
                if requested in (page.get("concept_id"), page.get("slug")):
                    candidate = (root / page.get("bundle_path", f"{page['slug']}.md")).resolve()
                    if candidate.is_file() and candidate.is_relative_to(root.resolve()):
                        filepath = candidate
                        break
            else:
                filepath = (root / filename).resolve()
        except (OSError, RuntimeError, ValueError):
            return None
    else:
        filepath = (root / filename).resolve()
    resolved_root = root.resolve()
    if not filepath.is_relative_to(resolved_root):
        return None
    if not filepath.exists():
        filepath_md = (root / f"{filename}.md").resolve()
        if filepath_md.exists() and filepath_md.is_relative_to(resolved_root):
            filepath = filepath_md
        else:
            return None
    if not filepath.is_file():
        return None
    try:
        content = filepath.read_text(encoding="utf-8", errors="replace")
        bundle_path = filepath.relative_to(resolved_root).as_posix()
        concept_id = bundle_path[:-3] if bundle_path.lower().endswith(".md") else bundle_path
        app_slug = next(
            (page["slug"] for page in get_all_wiki_pages(wiki)
             if page.get("bundle_path") == bundle_path),
            concept_id,
        )
        return {
            "content": content,
            "path": str(filepath.relative_to(PROJECT_ROOT)),
            "bundle_path": bundle_path,
            "concept_id": concept_id,
            "slug": app_slug,
            "name": filepath.stem,
            "filename": filepath.name,
            "modified": datetime.fromtimestamp(filepath.stat().st_mtime, tz=UTC),
            "wiki": wiki,
        }
    except Exception:
        return None


def is_text_file(filename: str) -> bool:
    suffix = Path(filename).suffix.lower()
    return suffix in (
        ".md", ".txt", ".json", ".sh", ".yaml", ".yml", ".py", ".html", ".css", ".ini", ".conf", ""
    )


def _build_raw_source_index(wiki: str = "main") -> dict[str, str]:
    """Index source filenames declared by top-level wiki pages in one pass."""
    root = wiki_path(wiki, create=False)
    if not root.exists():
        return {}
    sources: dict[str, str] = {}
    for f in root.iterdir():
        if f.suffix == ".md":
            try:
                content = f.read_text(encoding="utf-8", errors="replace")
                fm_match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
                if fm_match:
                    for line in fm_match.group(1).split("\n"):
                        if line.startswith("source:"):
                            src = line.split(":", 1)[1].strip().strip('"').strip("'")
                            if src:
                                sources.setdefault(src, f.stem)
            except Exception:
                pass
    return sources


def find_wiki_slug_for_raw(filename: str, wiki: str = "main") -> str | None:
    return _build_raw_source_index(wiki).get(filename)


def get_pending_files(wiki: str | None = None) -> list[dict]:
    """List un-ingested raw files, preserving wiki ownership for queued uploads.

    Legacy files directly inside ``raw/`` belong to ``main``. New API uploads
    encode the wiki in a unique queue filename so one wiki cannot consume
    another wiki's pending source.
    """
    from datetime import UTC
    files: list[dict] = []
    if RAW_DIR.exists():
        source_index = _build_raw_source_index()
        for f in sorted(RAW_DIR.iterdir()):
            if f.is_file() and f.name != ".gitkeep":
                queued = re.match(r"^pending__([a-z0-9-]+)__[0-9a-f]{32}__(.+)$", f.name)
                owner = queued.group(1) if queued else "main"
                source_name = queued.group(2) if queued else f.name
                if (wiki not in (None, "", "all") and owner != wiki) or (not queued and f.name in source_index):
                    continue
                stat = f.stat()
                size_kb = stat.st_size / 1024
                size_formatted = f"{size_kb:.1f} KB" if size_kb >= 1 else f"{stat.st_size} Bytes"
                mtime_formatted = datetime.fromtimestamp(stat.st_mtime, tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
                files.append({
                    "name": f.name,
                    "source_name": source_name,
                    "wiki": owner,
                    "size": stat.st_size,
                    "size_formatted": size_formatted,
                    "mtime_formatted": mtime_formatted,
                })
    return files


def save_to_ingestlater(item_type: str, title: str, content: str, wiki: str = "main") -> None:
    """Speichert eine URL oder einen Text in der Datei <wiki>/ingestlater.md."""
    from services.sync import request_sync_background
    from core.config import _atomic_write
    from core.file_locks import lock_path

    file_path = wiki_path(wiki) / "ingestlater.md"

    with lock_path(file_path):
        if not file_path.exists():
            template = (
                "# Ingest Later\n\n"
                "> Liste von URLs und Text-Schnipseln, die später ins Wiki eingepflegt werden sollen.\n\n"
                "## [LINK] Gemerkte URLs\n\n"
                "## [NOTE] Gemerkte Texte und Notizen\n\n"
            )
            _atomic_write(file_path, template)

        lines = file_path.read_text(encoding="utf-8").splitlines()
        new_lines: list[str] = []
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

        if item_type == "url":
            inserted = False
            for line in lines:
                new_lines.append(line)
                if "## [LINK] Gemerkte URLs" in line and not inserted:
                    desc = title if title else content
                    new_lines.append(f"- [ ] [{desc}]({content}) (Hinzugefügt: {timestamp})")
                    inserted = True
            if not inserted:
                new_lines.append("## [LINK] Gemerkte URLs")
                new_lines.append(f"- [ ] [{title or content}]({content}) (Hinzugefügt: {timestamp})")

        elif item_type == "text":
            inserted = False
            for line in lines:
                new_lines.append(line)
                if "## [NOTE] Gemerkte Texte und Notizen" in line and not inserted:
                    new_lines.append(f"### {title} (Hinzugefügt: {timestamp})\n")
                    new_lines.append(f"{content}\n")
                    inserted = True
            if not inserted:
                new_lines.append("## [NOTE] Gemerkte Texte und Notizen")
                new_lines.append(f"### {title} (Hinzugefügt: {timestamp})\n")
                new_lines.append(f"{content}\n")

        _atomic_write(file_path, "\n".join(new_lines) + "\n")
    invalidate_wiki_storage_stats(wiki)
    request_sync_background(wiki)


def get_recent_logs(wiki: str = "main", limit: int = 5) -> list[dict]:
    """Liest die neuesten Logbuch-Einträge aus <wiki>/log.md."""
    log_path = wiki_path(wiki, create=False) / "log.md"
    logs: list[dict] = []
    if log_path.exists():
        try:
            content = log_path.read_text(encoding="utf-8")
            sections = re.split(r"^##\s+(\d{4}-\d{2}-\d{2})", content, flags=re.MULTILINE)
            if len(sections) > 1:
                for i in range(len(sections) - 2, 0, -2):
                    date_str = sections[i].strip()
                    section_body = sections[i + 1].strip()
                    lines = section_body.splitlines()
                    for line in lines:
                        m = re.match(r"^\*\s+\*\*([^*]+)\*\*:\s*(.+)$", line.strip())
                        if m:
                            action = m.group(1).strip()
                            rest = m.group(2).strip()
                            if " - " in rest:
                                body, details = rest.split(" - ", 1)
                            else:
                                body, details = rest, ""
                            logs.append({
                                "date": date_str,
                                "action": action,
                                "details": details.strip(),
                                "body": body.strip(),
                            })
                            if len(logs) >= limit:
                                return logs
        except Exception:
            pass
    return logs


def get_wiki_trails(wiki: str = "main") -> list[dict]:
    """Sucht nach Seiten vom Typ 'trail' und parst ihren Pfad."""
    trails: list[dict] = []
    wiki_pages = get_all_wiki_pages(wiki)
    root = wiki_path(wiki)
    for page in wiki_pages:
        # The catalog already parsed each concept's type. Reading every page
        # body here made every normal page render perform a full corpus scan.
        if "trail" not in str(page.get("type", "")).lower():
            continue
        filepath = root / f"{page['slug']}.md"
        if filepath.exists():
            try:
                content = filepath.read_text(encoding="utf-8", errors="replace")
                fm_match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
                if fm_match:
                    is_trail = False
                    for line in fm_match.group(1).split("\n"):
                        if line.startswith("type:") and "trail" in line.split(":", 1)[1].lower():
                            is_trail = True

                    if is_trail:
                        path_section = ""
                        m = re.search(r"^##\s+Path\s*$", content, re.MULTILINE)
                        if m:
                            start = m.end()
                            nxt = re.search(r"^##\s+", content[start:], re.MULTILINE)
                            path_section = content[start:start + nxt.start()] if nxt else content[start:]

                        matches = re.findall(
                            r"\[(.*?)\]\((/.*?\.md|\./.*?\.md|.*?\.md|[^#:\s\)]+)\)",
                            path_section,
                        )
                        path_slugs: list[tuple[str, str]] = []
                        for display, target in matches:
                            t_slug = target.lstrip("/").replace(".md", "").lower().replace(" ", "-").replace("_", "-")
                            path_slugs.append((display.strip(), t_slug))

                        trails.append({
                            "slug": page["slug"],
                            "title": page["title"],
                            "path": path_slugs,
                        })
            except Exception:
                pass
    return trails
