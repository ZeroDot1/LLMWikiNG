# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Sync-Logik (Matrix-Index, index.md, Logbuch).

Portiert aus llmWiki.py.
"""

import asyncio

from services.async_utils import run_blocking
import logging
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, UTC
from pathlib import Path
from urllib.parse import quote

from core.config import wiki_path, DATA_DIR, invalidate_wiki_stats
from core.config import slugify_wiki
from core.paths import is_safe_bundle_file

log = logging.getLogger("llmwiking.sync")

SYNC_STATUS_FILE = DATA_DIR / "sync_status.json"
SYNC_CACHE_FILENAME = ".sync_cache.json"
SYSTEM_STEMS = {"index", "log", "ingestlater"}


@dataclass
class SyncStatus:
    wiki: str = ""
    matrix: bool = False
    index: bool = False
    messages: list[str] = field(default_factory=list)
    skipped: bool = False
    duration_ms: int = 0
    content_hash: str | None = None
    last_success: str | None = None
    last_attempt: str | None = None
    error: str | None = None
    pages_count: int = 0

    @property
    def success(self) -> bool:
        return self.matrix and self.index

    @property
    def summary(self) -> str:
        if self.skipped:
            return "Sync not needed (no changes)"
        parts = []
        parts.append(f"matrix: {'ok' if self.matrix else 'err'}")
        parts.append(f"index: {'ok' if self.index else 'err'}")
        return ", ".join(parts)


    def to_dict(self) -> dict:
        from dataclasses import asdict
        return asdict(self)

    @classmethod
    def load(cls, wiki: str) -> "SyncStatus":
        p = DATA_DIR / "sync_status"
        p.mkdir(parents=True, exist_ok=True)
        f = p / f"{wiki}.json"
        if f.exists():
            try:
                import json, dataclasses
                data = json.loads(f.read_text(encoding="utf-8"))
                known_fields = {field.name for field in dataclasses.fields(cls)}
                filtered = {k: v for k, v in data.items() if k in known_fields}
                return cls(**filtered)
            except (OSError, ValueError) as exc:
                log.warning("Could not load sync status for %s: %s", wiki, exc)
        return cls(wiki=wiki)

    def save(self) -> None:
        import json
        p = DATA_DIR / "sync_status"
        p.mkdir(parents=True, exist_ok=True)
        f = p / f"{self.wiki}.json"
        f.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

def _load_sync_times() -> dict[str, str]:
    if SYNC_STATUS_FILE.exists():
        try:
            import json
            return json.loads(SYNC_STATUS_FILE.read_text(encoding="utf-8"))
        except Exception as e:
            log.warning("sync_status.json fehlerhaft: %s", e)
            return {}
    return {}

def _save_sync_times(times: dict[str, str]) -> None:
    try:
        import json
        from core.config import _atomic_write
        SYNC_STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(SYNC_STATUS_FILE, json.dumps(times, indent=2, ensure_ascii=False))
    except Exception as e:
        log.warning("Konnte sync_status.json nicht schreiben: %s", e)

def _wiki_sync_hash_file(wiki: str = "main") -> Path:
    """Pfad zur Hash-Statusdatei im Wiki-Verzeichnis (ohne unerwünschtes mkdir)."""
    return wiki_path(wiki, create=False) / ".sync_hash"

def _load_wiki_sync_hash(wiki: str = "main") -> str | None:
    p = _wiki_sync_hash_file(wiki)
    try:
        if p.exists():
            return p.read_text(encoding="utf-8").strip()
    except OSError as exc:
        log.warning("Could not read sync hash for %s: %s", wiki, exc)
    return None

def _save_wiki_sync_hash(wiki: str = "main", value: str = "") -> None:
    p = _wiki_sync_hash_file(wiki)
    try:
        p.write_text(value, encoding="utf-8")
    except Exception as e:
        log.warning("Konnte .sync_hash für Wiki '%s' nicht schreiben: %s", wiki, e)

def _wiki_content_hash(wiki: str = "main") -> str:
    """Berechnet einen Hash über alle relevanten Wiki-Dateien (ohne index/log)."""
    import hashlib
    root = wiki_path(wiki, create=False)
    h = hashlib.sha256()
    if root.exists():
        try:
            files = sorted(root.rglob("*.md"))
        except OSError as e:
            log.warning("rglob fehlgeschlagen für Wiki '%s': %s", wiki, e)
            files = []
        for f in files:
            if not is_safe_bundle_file(f, root):
                continue
            if f.stem in SYSTEM_STEMS:
                continue
            try:
                h.update(f.relative_to(root).as_posix().encode("utf-8"))
                h.update(f.read_bytes())
            except OSError as e:
                log.warning("Datei '%s' nicht lesbar für Hash: %s", f, e)
                pass
    return h.hexdigest()

def _sync_cache_path(wiki: str = "main") -> Path:
    return wiki_path(wiki, create=False) / SYNC_CACHE_FILENAME


def _load_sync_cache(wiki: str = "main", default: dict | None = None) -> dict:
    p = _sync_cache_path(wiki)
    if p.exists():
        try:
            import json
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("Could not load sync cache for %s: %s", wiki, exc)
    return default or {"version": 1, "fingerprints": {}, "mtimes": {}, "last_sync": None}


def _save_sync_cache(cache: dict, wiki: str = "main") -> None:
    p = _sync_cache_path(wiki)
    try:
        import json
        p.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log.warning(".sync_cache.json nicht schreibbar: %s", e)


def _compute_blake2b_fingerprint(file_path: Path) -> str | None:
    import hashlib
    try:
        h = hashlib.blake2b(digest_size=16)
        h.update(file_path.read_bytes())
        return h.hexdigest()
    except Exception:
        return None


def _file_stat_signature(stat_result) -> str:
    """Use one stable signature format for delta-sync cache and fast checks."""
    return (
        f"{stat_result.st_dev}:{stat_result.st_ino}:{stat_result.st_mtime_ns}:"
        f"{stat_result.st_ctime_ns}:{stat_result.st_size}"
    )


def _compute_file_fingerprints(
    wiki: str = "main",
    previous_fingerprints: dict[str, str] | None = None,
    previous_mtimes: dict[str, str] | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Return fingerprints and stat signatures for relevant Markdown files.

    Reuse a digest only when file identity and change metadata all match. This
    avoids rereading unchanged page bodies on every delta sync while detecting
    normal in-place edits and atomic replacements.
    """
    root = wiki_path(wiki, create=False)
    fps: dict[str, str] = {}
    mtimes: dict[str, str] = {}
    if root.exists():
        try:
            files = sorted(root.rglob("*.md"))
        except OSError:
            return fps, mtimes
        for f in files:
            if not is_safe_bundle_file(f, root):
                continue
            rel_path = f.relative_to(root)
            rel = str(rel_path).replace("\\", "/")
            if any(part.startswith(".") for part in rel_path.parts) or f.stem in SYSTEM_STEMS:
                continue
            try:
                stat = f.stat()
                signature = _file_stat_signature(stat)
                mtimes[rel] = signature
            except OSError:
                continue
            previous_digest = (previous_fingerprints or {}).get(rel)
            if (
                previous_digest
                and (previous_mtimes or {}).get(rel) == signature
            ):
                fps[rel] = previous_digest
                continue
            fp = _compute_blake2b_fingerprint(f)
            if fp:
                fps[rel] = fp
    return fps, mtimes


def _get_changed_files_snapshot(
    wiki: str = "main",
) -> tuple[list[str], list[str], list[str], dict[str, str], dict[str, str]]:
    """Return delta paths plus the fingerprint snapshot used to find them."""
    cache = _load_sync_cache(wiki)
    old_fps = cache.get("fingerprints", {})
    old_mtimes = cache.get("mtimes", {})
    new_fps, new_mtimes = _compute_file_fingerprints(
        wiki, old_fps, old_mtimes
    )

    added = [f for f in new_fps if f not in old_fps]
    removed = [f for f in old_fps if f not in new_fps]
    changed = [f for f in new_fps if f in old_fps and new_fps[f] != old_fps[f]]

    return added, changed, removed, new_fps, new_mtimes


def _get_changed_files(wiki: str = "main") -> tuple[list[str], list[str], list[str]]:
    """Returns (added, changed, removed) file lists since last sync."""
    added, changed, removed, _, _ = _get_changed_files_snapshot(wiki)
    return added, changed, removed


def get_last_sync(wiki: str = "main") -> datetime | None:
    times = _load_sync_times()
    val = times.get(wiki)
    if val:
        try:
            return datetime.fromisoformat(val)
        except Exception:
            return None
    return None

def is_sync_needed(wiki: str = "main") -> bool:
    """Prüft, ob seit dem letzten Sync neue/geänderte Dateien im Wiki sind."""
    if wiki in ("all", "__all__"):
        from core.config import list_wikis
        return any(is_sync_needed(w["slug"]) for w in list_wikis())
    root = wiki_path(wiki, create=False)
    if not root.exists():
        return False

    cache = _load_sync_cache(wiki)
    old_fps = cache.get("fingerprints", {})
    old_mtimes = cache.get("mtimes", {})

    # Phase 1: Schneller mtime/size Vergleich vor teurem Hashing
    current_mtimes = {}
    try:
        for f in root.rglob("*.md"):
            if not is_safe_bundle_file(f, root):
                continue
            rel_path = f.relative_to(root)
            if any(part.startswith(".") for part in rel_path.parts) or f.stem in SYSTEM_STEMS:
                continue
            rel = str(rel_path).replace("\\", "/")
            try:
                stat = f.stat()
                current_mtimes[rel] = _file_stat_signature(stat)
            except OSError:
                pass
    except OSError:
        return True

    if old_fps and old_mtimes:
        if set(current_mtimes.keys()) != set(old_mtimes.keys()):
            return True
        if all(old_mtimes.get(name) == mtime_key for name, mtime_key in current_mtimes.items()):
            return False

    # Phase 2: Hash-Vergleich
    if not old_fps:
        last_hash = _load_wiki_sync_hash(wiki)
        if last_hash is None:
            times = _load_sync_times()
            last_hash = times.get(f"{wiki}::hash")
        if last_hash is None:
            log.info("Kein Sync-Status für Wiki '%s' -> Sync empfohlen", wiki)
            return True
        try:
            current_hash = _wiki_content_hash(wiki)
            return current_hash != last_hash
        except Exception as e:
            log.error("Hash für Wiki '%s' nicht berechenbar: %s", wiki, e)
            return True

    try:
        new_fps, _ = _compute_file_fingerprints(wiki)
    except Exception as e:
        log.error("Fingerprints für Wiki '%s' nicht berechenbar: %s", wiki, e)
        return True

    return old_fps != new_fps

async def is_sync_needed_async(wiki: str = "main") -> bool:
    """Async-Variante von :func:`is_sync_needed`."""
    return await run_blocking(is_sync_needed, wiki)

def set_last_sync(value: datetime | None = None, wiki: str = "main") -> None:
    times = _load_sync_times()
    base = value or datetime.now(UTC)
    times[wiki] = base.isoformat()

    content_hash: str | None = None
    try:
        content_hash = _wiki_content_hash(wiki)
    except Exception as e:
        log.error("Hash-Berechnung für Wiki '%s' fehlgeschlagen: %s", wiki, e)

    if content_hash is not None:
        times[f"{wiki}::hash"] = content_hash
        _save_wiki_sync_hash(wiki, content_hash)

    _save_sync_times(times)

def regenerate_index(wiki: str = "main") -> bool:
    """Baut <wiki>/index.md aus allen vorhandenen Seiten neu auf."""
    from services.wiki import _get_all_wiki_pages_uncached

    idx_path = wiki_path(wiki) / "index.md"
    pages = _get_all_wiki_pages_uncached(wiki)

    existing_frontmatter = ""
    try:
        current_index = idx_path.read_text(encoding="utf-8")
        match = re.match(
            r"\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)",
            current_index,
            re.DOTALL,
        )
        if match:
            existing_frontmatter = match.group(0).rstrip()
    except OSError:
        pass

    lines = [
        "# Wiki-Index",
        "",
        "> Automatisch gepflegtes Inhaltsverzeichnis.",
        f"> Aktualisiert am {datetime.now(UTC).strftime('%Y-%m-%d')}",
        "",
    ]

    pages_by_type: dict[str, list[dict]] = {}
    def relative_concept_url(page: dict) -> str:
        path = page.get("bundle_path", f"{page['slug']}.md")
        return "./" + "/".join(quote(part, safe="") for part in path.split("/"))

    for p in pages:
        ptype = p["type"].title()
        pages_by_type.setdefault(ptype, []).append(p)

    start_pages = [
        page for page in pages
        if any(word in page["title"].casefold() for word in ("overview", "source", "introduction", "getting started"))
    ]
    if start_pages:
        lines += ["## Start here", ""]
        for page in start_pages[:8]:
            lines.append(f"* [{page['title']}]({relative_concept_url(page)}) — {page['desc']}")
        lines.append("")

    lines += [
        "## Browse the pages",
        "",
        f"This wiki contains **{len(pages)} pages**. Use the wiki search for a topic or term, "
        "or browse the sections below.",
        "",
    ]

    for ptype, type_pages in sorted(pages_by_type.items()):
        lines.append(f"### {ptype} ({len(type_pages)})")
        lines.append("")
        if len(type_pages) > 24:
            for start in range(0, len(type_pages), 24):
                end = min(start + 24, len(type_pages))
                lines.append(f"#### Pages {start + 1}–{end}")
                lines.append("")
                for p in type_pages[start:end]:
                    lines.append(f"* [{p['title']}]({relative_concept_url(p)}) — {p['desc']}")
                lines.append("")
        else:
            for p in type_pages:
                lines.append(f"* [{p['title']}]({relative_concept_url(p)}) — {p['desc']}")
        lines.append("")

    if not pages:
        lines.append("_Noch keine Seiten im Wiki._")

    lines += [
        "",
        "## Statistik",
        "",
        f"- **Seiten gesamt:** {len(pages)}",
        f"- **Letzte Aktualisierung:** {datetime.now(UTC).strftime('%Y-%m-%d')}",
        "",
    ]

    body = "\n".join(lines) + "\n"
    if existing_frontmatter:
        body = f"{existing_frontmatter}\n\n{body}"
    idx_path.write_text(body, encoding="utf-8")
    return True


def sync_tags_for_wiki(wiki: str = "main") -> int:
    """Scannet alle Seiten im Wiki, generiert automatisch fehlende Tags im Frontmatter und aktualisiert data/tags.json."""
    from services.tags import (
        extract_tags,
        auto_generate_tags_for_content,
        replace_tag_index,
    )
    from services.editor import ensure_okf_frontmatter
    from services.okf import _frontmatter

    root = wiki_path(wiki, create=False)
    if not root.exists():
        return 0

    updated_count = 0
    known_tags: set[str] = set()
    tag_index: dict[str, list[dict]] = {}
    for f in root.rglob("*.md"):
        if not is_safe_bundle_file(f, root):
            continue
        if f.stem in SYSTEM_STEMS:
            continue
        try:
            content = f.read_text(encoding="utf-8", errors="replace")
            has_frontmatter, metadata, parse_error = _frontmatter(content)
            if not has_frontmatter or parse_error or metadata is None:
                continue
            concept_type = metadata.get("type")
            if not isinstance(concept_type, str) or not concept_type.strip():
                continue
            tags = extract_tags(content)
            title_match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
            title = str(metadata.get("title") or (title_match.group(1) if title_match else f.stem))
            if not tags:
                new_tags = auto_generate_tags_for_content(
                    content,
                    title=title,
                    wiki=wiki,
                    existing_tags=known_tags,
                )
                if new_tags:
                    new_content = ensure_okf_frontmatter(content, title=title, tags=new_tags, updated_by="sync")
                    f.write_text(new_content, encoding="utf-8")
                    tags = extract_tags(new_content)
                    updated_count += 1
            known_tags.update(tags)
            slug = str(f.relative_to(root).with_suffix("")).lower().replace("\\", "/")
            slug = slug.replace(" ", "-").replace("_", "-")
            page = {
                "slug": slug,
                "title": title,
                "type": concept_type.strip().lower(),
            }
            for tag in tags:
                tag_index.setdefault(tag, []).append(page)
        except Exception as e:
            log.warning("Fehler beim Auto-Tagging der Datei %s: %s", f.name, e)

    replace_tag_index(wiki, tag_index)
    if updated_count:
        invalidate_wiki_stats(wiki)
    return updated_count

def _get_pages_count(wiki: str) -> int:
    root = wiki_path(wiki, create=False)
    if not root.exists():
        return 0
    return len([f for f in root.rglob("*.md") if f.stem not in SYSTEM_STEMS])

def do_sync(wiki: str = "main", force: bool = False) -> dict:
    """Vollständiger Sync: Matrix-Index + index.md regenerieren + timestamp setzen."""
    return asyncio.run(do_sync_async(wiki, force=force))


def _matrix_registry_rows(wiki: str, registry_path: Path) -> list[tuple[str, str]]:
    """Liefert (doc_id, md_path) aller Registry-Einträge eines Wikis."""
    import sqlite3

    if not registry_path.exists():
        return []
    conn = sqlite3.connect(str(registry_path), timeout=10)
    try:
        cur = conn.execute(
            "SELECT doc_id, md_path FROM doc_registry WHERE wiki_id = ?", (wiki,)
        )
        return cur.fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _read_matrix_index_document(wiki: str, md_file: Path) -> dict | None:
    """Read and parse one Markdown document for Matrix indexing."""
    try:
        rel = md_file.relative_to(wiki_path(wiki))
        if rel.parts and rel.parts[0].startswith("."):
            return None
        if md_file.suffix.lower() != ".md":
            return None
        if md_file.stem in SYSTEM_STEMS:
            return None
        if not is_safe_bundle_file(md_file, wiki_path(wiki)):
            return None

        content = md_file.read_text(encoding="utf-8", errors="replace")
        body = re.sub(r"^---.*?---\s*", "", content, flags=re.DOTALL)
        title_match = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
        title = title_match.group(1).strip() if title_match else md_file.stem.title()

        doc_id = str(rel.with_suffix("")).replace("\\", "/")
        md_path = str(rel).replace("\\", "/")

        fm = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
        if not fm:
            return None
        from services.okf import _frontmatter

        has_frontmatter, metadata, parse_error = _frontmatter(content)
        if not has_frontmatter or parse_error or metadata is None:
            return None
        concept_type = metadata.get("type")
        if not isinstance(concept_type, str) or not concept_type.strip():
            return None
        tags = ""
        from services.tags import parse_tags_from_fm

        tags = ",".join(parse_tags_from_fm(fm.group(1)))

        return {"wiki_id": wiki, "doc_id": doc_id, "title": title,
                "content": content, "tags": tags, "md_path": md_path,
                "doc_type": concept_type.strip().lower()}
    except OSError:
        raise
    except Exception as e:
        log.warning("Matrix-Delta-Sync: Index für '%s' fehlgeschlagen: %s", md_file, e)
        return None


async def _matrix_index_md_file(matrix_indexer, wiki: str, md_file: Path) -> bool | None:
    """Read a file off-loop, then enqueue it without unbounded buffering."""
    try:
        document = await run_blocking(_read_matrix_index_document, wiki, md_file)
    except OSError as exc:
        log.warning("Matrix-Delta-Sync: Datei '%s' ist nicht lesbar: %s", md_file, exc)
        return None
    if document is None:
        return False
    return await matrix_indexer.index_document_async(**document)


def _existing_sync_files(root: Path, relative_paths: list[str]) -> list[Path]:
    """Resolve existing sync candidates in one worker-pool filesystem pass."""
    if not root.exists():
        return []
    paths = []
    for relative_path in relative_paths:
        target = root / relative_path
        if target.is_file():
            paths.append(target)
    return paths


async def do_matrix_sync_async(
    wiki: str = "main",
    force: bool = False,
    matrix_indexer=None,
) -> dict:
    """Matrix-basierter Delta-Sync.

    Indexiert nur neue/geänderte Dateien in die persistenten SQLite-Shards,
    entfernt gelöschte Dokumente über die Registry und aktualisiert danach
    index.md, Tag-Index und Sync-Status.
    """
    import time as _time

    wiki = slugify_wiki(wiki)
    _start = _time.monotonic()
    status = await run_blocking(SyncStatus.load, wiki)
    status.wiki = wiki
    status.messages = []
    status.last_attempt = datetime.now(UTC).isoformat()


    lock = get_wiki_lock(wiki)
    async with lock:
        if matrix_indexer is None:
            status.matrix = False
            status.index = False
            status.error = "Matrix-Indexer nicht aktiv"
            status.messages.append("Matrix-Indexer nicht aktiv")
            status.duration_ms = int((_time.monotonic() - _start) * 1000)
            await run_blocking(status.save)
            return {"matrix": False, "index": False, "messages": status.messages,
                    "skipped": False, "duration_ms": status.duration_ms, "_status": status}

        root = await run_blocking(wiki_path, wiki, create=False)

        # Generate missing tags before reading changed documents into Matrix.
        # Otherwise the fingerprint cache records post-tag files while search
        # retains the pre-tag content until another edit occurs.
        try:
            updated_tags_count = await run_blocking(sync_tags_for_wiki, wiki)
            if updated_tags_count > 0:
                status.messages.append(
                    f"Tags für {updated_tags_count} Seite(n) automatisch generiert und indiziert"
                )
            else:
                status.messages.append("Tag-Index in data/tags.json aktualisiert")
        except Exception as e:
            status.messages.append(f"Tag-Sync Fehler: {e}")

        if force:
            # Vollständiger Neuaufbau: alle Dateien indexieren,
            # Registry-Einträge ohne Datei entfernen.
            def _collect_markdown() -> list[Path]:
                return sorted(root.rglob("*.md")) if root.exists() else []
            to_index = await run_blocking(_collect_markdown)
            sync_fingerprints: dict[str, str] | None = None
            sync_mtimes: dict[str, str] | None = None
            current_ids = set()
            for md_file in to_index:
                rel = md_file.relative_to(root)
                if rel.parts and rel.parts[0].startswith("."):
                    continue
                if md_file.stem in SYSTEM_STEMS:
                    continue
                indexed = await _matrix_index_md_file(matrix_indexer, wiki, md_file)
                if indexed is not False:
                    current_ids.add(str(rel.with_suffix("")).replace("\\", "/"))
            registry = await run_blocking(_matrix_registry_rows, wiki, matrix_indexer._registry_path)
            for doc_id, _md_path in registry:
                if doc_id not in current_ids:
                    await matrix_indexer.remove_document_async(wiki, doc_id)
        else:
            (
                added,
                changed,
                removed,
                sync_fingerprints,
                sync_mtimes,
            ) = await run_blocking(_get_changed_files_snapshot, wiki)
            if added:
                status.messages.append(f"Neue Seiten: {', '.join(added)}")
            if changed:
                status.messages.append(f"Geänderte Seiten: {', '.join(changed)}")
            if removed:
                status.messages.append(f"Gelöschte Seiten: {', '.join(removed)}")

            sync_files = await run_blocking(
                _existing_sync_files, root, added + changed
            )
            for target_file in sync_files:
                rel_name = target_file.relative_to(root).as_posix()
                if Path(rel_name).stem in SYSTEM_STEMS:
                    continue
                indexed = await _matrix_index_md_file(matrix_indexer, wiki, target_file)
                if indexed is False:
                    await matrix_indexer.remove_document_async(
                        wiki, str(Path(rel_name).with_suffix("")).replace("\\", "/")
                    )

            if removed:
                def _load_registry_if_wiki_exists():
                    if not root.exists():
                        return []
                    return _matrix_registry_rows(
                        wiki, matrix_indexer._registry_path
                    )

                registry = await run_blocking(_load_registry_if_wiki_exists)
                for doc_id, md_path in registry:
                    if md_path in removed or Path(md_path).name in removed:
                        await matrix_indexer.remove_document_async(wiki, doc_id)


        await matrix_indexer._write_queue.join()
        from services.matrix_searcher import invalidate_search_cache
        await run_blocking(invalidate_search_cache, wiki)
        status.matrix = True
        status.messages.append("Matrix-Index aktualisiert")

        try:
            await run_blocking(regenerate_index, wiki)
            status.index = True
            status.messages.append("index.md neu aufgebaut")
        except Exception as e:
            status.messages.append(f"index.md Fehler: {e}")

        if status.matrix and status.index:
            from services.cache import invalidate_wiki_cache
            await asyncio.gather(
                run_blocking(invalidate_wiki_cache, wiki),
                run_blocking(invalidate_wiki_stats, wiki),
            )

        try:
            log_msg = f"matrix: {'ok' if status.matrix else 'err'} | index: {'ok' if status.index else 'err'}"
            await run_blocking(
                append_okf_log,
                "sync",
                "Webserver-Sync (Matrix)",
                log_msg,
                wiki
            )
        except Exception as exc:
            log.warning("Could not append sync audit entry for %s: %s", wiki, exc)

        await run_blocking(set_last_sync, datetime.now(UTC), wiki)

        fps, mtimes = await run_blocking(
            _compute_file_fingerprints,
            wiki,
            sync_fingerprints,
            sync_mtimes,
        )
        await run_blocking(_save_sync_cache, {
            "version": 1,
            "fingerprints": fps,
            "mtimes": mtimes,
            "last_sync": datetime.now(UTC).isoformat(),
        }, wiki)

        status.duration_ms = int((_time.monotonic() - _start) * 1000)
        status.last_success = datetime.now(UTC).isoformat()
        status.pages_count = await run_blocking(_get_pages_count, wiki)
        await run_blocking(status.save)

        return {
            "matrix": status.matrix,
            "index": status.index,
            "messages": status.messages,
            "skipped": status.skipped,
            "duration_ms": status.duration_ms,
            "_status": status,
        }

async def do_sync_async(wiki: str = "main", force: bool = False) -> dict:
    """Async-Variante von :func:`do_sync`.

    Delegiert die eigentliche Arbeit an :func:`do_matrix_sync_async`, das das
    per-Wiki-``asyncio.Lock`` intern verwaltet (kein Doppel-Lock → kein Deadlock).
    """
    status = await run_blocking(SyncStatus.load, wiki)
    status.wiki = wiki
    status.messages = []
    status.last_attempt = datetime.now(UTC).isoformat()

    needed = await is_sync_needed_async(wiki)
    if not needed and not force:
        status.matrix = True
        status.index = True
        status.skipped = True
        status.messages.append("Sync not needed (no changes)")
        status.duration_ms = 0
        status.pages_count = await run_blocking(_get_pages_count, wiki)
        await run_blocking(status.save)
        return {
            "matrix": status.matrix,
            "index": status.index,
            "messages": status.messages,
            "skipped": status.skipped,
            "duration_ms": status.duration_ms,
            "_status": status,
        }

    shared_indexer = get_runtime_matrix_indexer()
    if shared_indexer is not None:
        return await do_matrix_sync_async(wiki, force=force, matrix_indexer=shared_indexer)

    from services.matrix_indexer import MatrixIndexer
    indexer = MatrixIndexer()
    await indexer.start()
    try:
        return await do_matrix_sync_async(wiki, force=force, matrix_indexer=indexer)
    finally:
        await indexer.stop()

def append_okf_log(action: str, title: str, details: str = "", wiki: str = "main") -> None:
    """Schreibt einen OKF-konformen Logbucheintrag (## YYYY-MM-DD mit Bullets)."""
    log_path = wiki_path(wiki) / "log.md"
    today_str = datetime.now(UTC).strftime("%Y-%m-%d")

    action_type = "Update"
    if action.lower() in ("ingest", "create", "creation"):
        action_type = "Creation"
    elif action.lower() in ("delete", "remove", "deprecation"):
        action_type = "Deprecation"

    log_entry = f"* **{action_type}**: {title}"
    if details:
        log_entry += f" - {details}"

    from core.config import _atomic_write
    from core.file_locks import lock_path
    with lock_path(log_path):
        _append_okf_log_locked(log_path, today_str, log_entry, _atomic_write)


def _append_okf_log_locked(log_path: Path, today_str: str, log_entry: str, atomic_write) -> None:
    """Read-modify-write the reserved activity log under its shared file lock."""

    if not log_path.exists():
        atomic_write(
            log_path,
            f"# Wiki-Aktivitätslogbuch\n\n"
            f"## {today_str}\n"
            f"{log_entry}\n",
        )
        return

    content = log_path.read_text(encoding="utf-8")
    # Older releases wrote OKF metadata into reserved log.md files. Remove
    # that legacy block when appending so writes migrate existing logs too.
    if content.startswith("---"):
        legacy_frontmatter = re.match(
            r"\A---[ \t]*\r?\n.*?^---[ \t]*\r?\n?",
            content,
            flags=re.DOTALL | re.MULTILINE,
        )
        if legacy_frontmatter:
            content = content[legacy_frontmatter.end():].lstrip("\r\n")
    if not re.search(r"(?m)^# .+", content):
        content = "# Wiki-Aktivitätslogbuch\n\n" + content.strip() + "\n"

    header = f"## {today_str}"
    if header in content:
        pos = content.find(header) + len(header)
        eol = content.find("\n", pos)
        if eol == -1:
            eol = len(content)
        new_content = content[:eol] + f"\n{log_entry}" + content[eol:]
    else:
        # OKF log dates are newest first. Insert a new day immediately after
        # the log title instead of appending it after older history.
        title_match = re.search(r"(?m)^# .+\n", content)
        if title_match:
            insert_at = title_match.end()
            new_content = (
                content[:insert_at].rstrip()
                + f"\n\n{header}\n{log_entry}\n\n"
                + content[insert_at:].lstrip("\n")
            )
        else:
            new_content = content.rstrip() + f"\n\n{header}\n{log_entry}\n"

    atomic_write(log_path, new_content)


_wiki_locks: dict[str, tuple[asyncio.AbstractEventLoop, asyncio.Lock]] = {}
_wiki_locks_guard = threading.Lock()

def get_wiki_lock(wiki: str) -> asyncio.Lock:
    """Liefert das asynchrone Lock für ein bestimmtes Wiki.

    asyncio.Lock ist an den ersten Event-Loop gebunden, in dem es verwendet wird.
    Da ``do_sync`` via ``asyncio.run`` immer wieder neue Loops erzeugt (Threads,
    MCP, Tests), wird das Lock pro Event-Loop gecacht und bei Loop-Wechsel neu
    erstellt, sonst schlägt der zweite Aufruf mit „bound to a different event
    loop" fehl.
    """
    loop = asyncio.get_running_loop()
    with _wiki_locks_guard:
        entry = _wiki_locks.get(wiki)
        if entry is None or entry[0] is not loop:
            entry = (loop, asyncio.Lock())
            _wiki_locks[wiki] = entry
        return entry[1]

_active_syncs: set[str] = set()
_pending_syncs: set[str] = set()
_pending_force: set[str] = set()
_sync_state_locks: dict[asyncio.AbstractEventLoop, asyncio.Lock] = {}
_sync_state_locks_guard = threading.Lock()

# Shared runtime loop + MatrixIndexer registered by FastAPI lifespan so
# worker-thread callers (MCP, sync routes) coalesce onto the main loop
# instead of spawning unbounded threads and competing MatrixIndexers.
_runtime_loop: asyncio.AbstractEventLoop | None = None
_runtime_matrix_indexer = None
_runtime_guard = threading.Lock()

# Fallback per-wiki coalescing when no runtime loop is active (CLI / tests).
_bg_thread_active: set[str] = set()
_bg_thread_pending: set[str] = set()
_bg_thread_force: set[str] = set()
_bg_thread_guard = threading.Lock()


def register_background_sync_runtime(
    loop: asyncio.AbstractEventLoop | None,
    matrix_indexer=None,
) -> None:
    """Registriert den Haupt-Event-Loop und den gemeinsamen MatrixIndexer."""
    global _runtime_loop, _runtime_matrix_indexer
    with _runtime_guard:
        _runtime_loop = loop
        _runtime_matrix_indexer = matrix_indexer


def get_runtime_matrix_indexer():
    """Return the shared indexer only to callers on its owning event loop."""
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        return None
    with _runtime_guard:
        if (
            _runtime_loop is current_loop
            and _runtime_loop.is_running()
            and _runtime_matrix_indexer is not None
            and getattr(_runtime_matrix_indexer, "_running", False)
        ):
            return _runtime_matrix_indexer
    return None


def _get_sync_state_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    with _sync_state_locks_guard:
        lock = _sync_state_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            _sync_state_locks[loop] = lock
        return lock


async def _run_bg_sync_loop(wiki: str) -> None:
    """Interne Schleife, die den Hintergrund-Sync für ein Wiki ausführt und ggf. wiederholt."""
    state_lock = _get_sync_state_lock()
    # Short debounce so bursts of writes coalesce into a single sync pass.
    await asyncio.sleep(0.25)
    while True:
        async with state_lock:
            force = wiki in _pending_force
            _pending_force.discard(wiki)
        try:
            with _runtime_guard:
                shared_indexer = _runtime_matrix_indexer
            if shared_indexer is not None and getattr(shared_indexer, "_running", False):
                needed = True if force else await is_sync_needed_async(wiki)
                if needed:
                    await do_matrix_sync_async(wiki, force=force, matrix_indexer=shared_indexer)
            else:
                await do_sync_async(wiki, force=force)
        except Exception as exc:
            from services.errorlog import append_error
            await run_blocking(append_error, "sync", f"Background-Sync für Wiki '{wiki}' fehlgeschlagen", exc=exc)

        async with state_lock:
            if wiki in _pending_syncs:
                _pending_syncs.discard(wiki)
                await asyncio.sleep(0.15)
            else:
                _active_syncs.discard(wiki)
                break


def _run_bg_sync_thread(wiki: str) -> None:
    """Fallback-Workerthread mit Coalescing, falls kein Haupt-Event-Loop registriert ist."""
    import time as _time
    _time.sleep(0.2)
    while True:
        with _bg_thread_guard:
            force = wiki in _bg_thread_force
            _bg_thread_force.discard(wiki)
        try:
            do_sync(wiki, force=force)
        except Exception as exc:
            from services.errorlog import append_error
            append_error("sync", f"Background-Sync für Wiki '{wiki}' fehlgeschlagen", exc=exc)
        with _bg_thread_guard:
            if wiki in _bg_thread_pending:
                _bg_thread_pending.discard(wiki)
            else:
                _bg_thread_active.discard(wiki)
                break


def request_sync_background(wiki: str = "main", force: bool = False) -> None:
    """Fordert einen Wiki-Sync im Hintergrund an (nicht-blockierend, coalesced)."""
    from services.cache import invalidate_wiki_cache

    invalidate_wiki_cache(wiki)
    invalidate_wiki_stats(wiki)
    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        running_loop = None

    if running_loop and running_loop.is_running():
        running_loop.create_task(_trigger_bg_sync(wiki, force=force))
        return

    with _runtime_guard:
        main_loop = _runtime_loop

    if main_loop is not None and main_loop.is_running():
        asyncio.run_coroutine_threadsafe(_trigger_bg_sync(wiki, force=force), main_loop)
        return

    with _bg_thread_guard:
        if wiki in _bg_thread_active:
            _bg_thread_pending.add(wiki)
            if force:
                _bg_thread_force.add(wiki)
            return
        _bg_thread_active.add(wiki)
        if force:
            _bg_thread_force.add(wiki)

    t = threading.Thread(
        target=_run_bg_sync_thread, args=(wiki,),
        daemon=True, name=f"sync-{wiki}"
    )
    t.start()


async def _trigger_bg_sync(wiki: str, force: bool = False) -> None:
    """Hilfsfunktion, um die Hintergrundschleife atomar zu starten."""
    state_lock = _get_sync_state_lock()
    async with state_lock:
        if wiki in _active_syncs:
            if force:
                _pending_force.add(wiki)
            _pending_syncs.add(wiki)
            return
        _active_syncs.add(wiki)
        if force:
            _pending_force.add(wiki)

    await _run_bg_sync_loop(wiki)


def is_source_mtime_sync_needed(source_mtime_ns: int, indexed_mtime_ns: int | None) -> bool:
    """Return True when a source file has changed or was never indexed."""
    if indexed_mtime_ns is None:
        return True
    return int(source_mtime_ns) > int(indexed_mtime_ns)
