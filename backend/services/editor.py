# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Editor-Helfer (OKF-Frontmatter-Sicherstellung).

Portiert aus editor.py.
"""

import hashlib
import re
from datetime import datetime, UTC

import yaml


def _compute_content_hash(text: str) -> str:
    """Berechnet einen SHA-256-Hash des Hauptinhalts (Body ohne Frontmatter)."""
    body = re.sub(r"^---.*?---\s*", "", text, flags=re.DOTALL)
    return hashlib.sha256(body.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


def update_content_hash(content: str, updated_by: str = "web") -> str:
    """Aktualisiert ``content_hash``, ``updated`` und ``updated_by`` in
    existierendem Frontmatter, ohne andere Felder zu verändern.

    Wird bei jedem Speichern einer bestehenden OKF-Seite aufgerufen, damit
    Conflict-Detection beim nächsten Laden korrekte Hashes vorfindet.

    Args:
        content: Vollständiger Seiteninhalt mit Frontmatter.
        updated_by: Quelle der Änderung (``"web"``, ``"mcp"``, ``"cli"``).
    """
    fm_match = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", content, re.DOTALL)
    if not fm_match:
        return content

    from services.okf import load_okf_frontmatter
    try:
        post = load_okf_frontmatter(content)
    except Exception:
        return content
    fm_data = dict(post.metadata)
    new_content_hash = _compute_content_hash(content)
    meaningful_content_change = fm_data.get("content_hash") != new_content_hash

    fm_data["content_hash"] = new_content_hash
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    fm_data["updated"] = now_iso
    fm_data["updated_by"] = updated_by
    # Keep producer-defined lifecycle values intact. OKF v0.3 consumers must
    # not treat unknown statuses as stable, but still preserve them on write.
    if fm_data.get("status") in (None, ""):
        fm_data["status"] = "stable"
    if meaningful_content_change:
        generated = fm_data.get("generated")
        generated = dict(generated) if isinstance(generated, dict) else {}
        generated["by"] = f"llmwiking/{updated_by}"
        generated["at"] = now_iso
        fm_data["generated"] = generated
    else:
        fm_data.setdefault("generated", {"by": f"llmwiking/{updated_by}", "at": now_iso})

    new_fm = yaml.dump(fm_data, sort_keys=False, allow_unicode=True)
    body = content[fm_match.end():]
    from services.quality import stamp_source_fingerprints
    return stamp_source_fingerprints(f"---\n{new_fm}---\n{body}")


def save_editor_page(
    filepath, wiki: str, slug: str, content: str, *,
    client_loaded_hash: str | None = None, force: bool = False, is_wiki: bool = True,
) -> tuple[str, dict | None]:
    """Check conflicts, preserve history, and atomically save under one path lock."""
    from core.config import _atomic_write
    from core.file_locks import lock_path

    with lock_path(filepath):
        exists = filepath.is_file()
        if exists and is_wiki and not force:
            conflict = detect_conflict(
                wiki, slug, content, client_loaded_hash=client_loaded_hash,
            )
            if conflict:
                return "", conflict
        action = "Update" if exists else "Creation"
        if exists and is_wiki:
            try:
                from services.history import save_version
                save_version(
                    wiki, slug, filepath.read_text(encoding="utf-8", errors="replace")
                )
            except Exception:
                pass
        _atomic_write(filepath, content)
        return action, None


def ensure_okf_frontmatter(content: str, title: str | None = None, tags: list[str] | None = None, updated_by: str = "web") -> str:
    """Stellt sicher, dass der Inhalt OKF-konformes YAML-Frontmatter mit type-Feld hat."""
    fm_match = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", content, re.DOTALL)
    if fm_match:
        fm_text = fm_match.group(1)
        try:
            from services.okf import load_okf_frontmatter
            fm_data = dict(load_okf_frontmatter(content).metadata)
            if isinstance(fm_data, dict) and "type" in fm_data:
                # User-authored OKF is valid even without tags, but every
                # write path must apply the same automatic tag policy.
                if not fm_data.get("tags"):
                    from services.tags import extract_tags, auto_generate_tags_for_content
                    detected = extract_tags(content)
                    if not detected:
                        detected = auto_generate_tags_for_content(
                            content, title=title or fm_data.get("title", "")
                        )
                    fm_data["tags"] = detected
                    new_fm = yaml.safe_dump(fm_data, sort_keys=False, allow_unicode=True)
                    content = f"---\n{new_fm}---\n{content[fm_match.end():]}"
                return update_content_hash(content, updated_by=updated_by)
        except Exception:
            pass
        body = content[fm_match.end():]
    else:
        body = content

    page_title = title or "Neue Seite"
    content_hash = _compute_content_hash(content)
    
    if not tags:
        from services.tags import extract_tags, auto_generate_tags_for_content
        tags = extract_tags(content)
        if not tags:
            tags = auto_generate_tags_for_content(content, title=page_title)

    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    metadata = {
        "type": "Concept",
        "title": page_title,
        "description": "",
        "resource": "",
        "tags": tags or [],
        "content_hash": content_hash,
        "updated": now_iso,
        "updated_by": updated_by,
        "generated": {"by": f"llmwiking/{updated_by}", "at": now_iso},
        "status": "stable",
    }
    serialized = yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True).rstrip()
    new_fm = f"---\n{serialized}\n---\n\n"
    return new_fm + body.lstrip("\n")


def detect_conflict(wiki: str, slug: str, incoming_content: str, client_loaded_hash: str | None = None) -> dict | None:
    """Prüft auf Bearbeitungskonflikt.
    
    Vergleicht den ``client_loaded_hash`` (den Hash den der Client beim Laden
    gesehen hat) mit dem aktuell gespeicherten ``content_hash`` im Frontmatter auf Disk.
    Wenn kein ``client_loaded_hash`` übergeben wird oder dieser übereinstimmt, liegt kein Konflikt vor.
    
    Args:
        wiki: Wiki-Slug.
        slug: Seiten-Slug.
        incoming_content: Der neu eingehende Inhalt (mit Frontmatter).
        client_loaded_hash: Hash des Inhalts zum Zeitpunkt des Ladens.
    
    Returns:
        Dict mit Konflikt-Details oder None, wenn kein Konflikt.
    """
    if not client_loaded_hash:
        return None

    from core.config import wiki_path as _wp
    fp = _wp(wiki) / f"{slug}.md"
    if not fp.exists():
        return None
    current_text = fp.read_text(encoding="utf-8", errors="replace")
    fm = re.search(r"^---\s*\n(.*?)\n---", current_text, re.DOTALL)
    if not fm:
        return None
    for line in fm.group(1).split("\n"):
        if line.startswith("content_hash:"):
            stored_hash = line.split(":", 1)[1].strip().strip('"').strip("'")
            if stored_hash and stored_hash != client_loaded_hash:
                return {
                    "slug": slug,
                    "wiki": wiki,
                    "stored_hash": stored_hash,
                    "client_hash": client_loaded_hash,
                    "detail": "Seite wurde seit dem letzten Laden extern bearbeitet.",
                }
    return None
