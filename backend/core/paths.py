# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Safe Path Helpers.

Prevents Path-Traversal attacks by validating that wiki roots and file paths
remain strictly within allowed directory bounds.
"""

import re
from pathlib import Path
from core.config import slugify_wiki


class UnsafePathError(ValueError):
    """Raised when a path leaves allowed root boundaries or contains path traversal."""
    pass


def is_safe_bundle_file(path: Path, root: Path) -> bool:
    """Reject any file reached through a symlink outside an OKF bundle root."""
    try:
        resolved_root = root.resolve()
        resolved_path = path.resolve(strict=False)
        return resolved_path.is_relative_to(resolved_root)
    except (OSError, RuntimeError):
        return False


def safe_wiki_root(wiki: str) -> Path:
    """Returns resolved wiki root directory, guaranteed to be inside WIKIS_ROOT."""
    from core.config import WIKIS_ROOT, wiki_path
    root = wiki_path(wiki).resolve()
    base = WIKIS_ROOT.resolve()
    if not root.is_relative_to(base):
        raise UnsafePathError(f"Ungültiger Wiki-Pfad: {wiki}")
    root.mkdir(parents=True, exist_ok=True)
    return root


def safe_page_path(wiki: str, slug: str, *, create_parents: bool = True) -> Path:
    """Return a safe Markdown path while preserving OKF directory hierarchy."""
    root = safe_wiki_root(wiki)
    clean_slug = re.sub(r"\.md$", "", slug.strip(), flags=re.IGNORECASE).replace("\\", "/")
    parts = clean_slug.split("/")
    if not clean_slug or any(part in ("", ".", "..") for part in parts):
        raise UnsafePathError(f"Path-Traversal blockiert: {slug}")
    if any(part.startswith(".") for part in parts):
        raise UnsafePathError(f"Hidden bundle paths are not concepts: {slug}")
    requested_id = "/".join(parts)
    if parts[-1].lower() not in ("index", "log", "ingestlater"):
        # Existing imported OKF concepts may use case-sensitive paths and
        # spaces. Resolve those exact IDs before applying our producer slug
        # policy for newly created pages.
        try:
            from services.wiki import get_all_wiki_pages
            for page in get_all_wiki_pages(wiki):
                if requested_id in (page.get("concept_id"), page.get("slug")):
                    existing = (root / page.get("bundle_path", f"{page['slug']}.md")).resolve()
                    if not existing.is_relative_to(root):
                        raise UnsafePathError(f"Path leaves wiki bundle: {slug}")
                    if create_parents:
                        existing.parent.mkdir(parents=True, exist_ok=True)
                    return existing
        except ImportError:
            pass
    safe_parts = [slugify_wiki(part) for part in parts]
    if any(not part for part in safe_parts):
        raise UnsafePathError(f"Ungültiger Seiten-Slug: {slug}")
    safe_name = "/".join(safe_parts)
    if safe_parts[-1] in ("index", "log", "ingestlater"):
        raise UnsafePathError(f"Ungültiger Seiten-Slug: {slug}")
    if len(safe_name) > 120:
        raise UnsafePathError(f"Seiten-Slug zu lang (max. 120 Zeichen): {slug}")
    path = (root / f"{safe_name}.md").resolve()
    if not path.is_relative_to(root):
        raise UnsafePathError(f"Path-Traversal blockiert: {slug}")
    if create_parents:
        path.parent.mkdir(parents=True, exist_ok=True)
    return path
