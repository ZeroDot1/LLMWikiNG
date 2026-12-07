# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared source metadata, readable citation footer, and missing-source audit."""

from __future__ import annotations

import hashlib
import html
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import frontmatter

_SOURCE_HEADING = re.compile(r"(?im)^##\s+(?:sources|quellen)\s*$")
_SYSTEM_PAGES = {"index.md", "log.md", "ingestlater.md"}


def normalize_sources(value: Any) -> list[dict[str, Any]]:
    """Normalize source objects or one-source-per-line editor input."""
    if value is None or value == "":
        return []
    if isinstance(value, dict):
        items = [value]
    elif isinstance(value, str):
        items = []
        for line in value.splitlines():
            line = line.strip().lstrip("-• ").strip()
            if not line:
                continue
            md_link = re.fullmatch(r"\[([^]]+)\]\(([^)]+)\)", line)
            if md_link:
                items.append({"title": md_link.group(1).strip(), "resource": md_link.group(2).strip()})
            else:
                items.append({"resource": line})
    elif isinstance(value, list):
        items = value
    else:
        raise ValueError("sources must be a source object, string, or list")

    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if isinstance(item, str):
            item = {"resource": item.strip()}
        if not isinstance(item, dict):
            raise ValueError("each source must be an object or resource string")
        resource = item.get("resource")
        if not isinstance(resource, str) or not resource.strip():
            raise ValueError("each source requires a non-empty resource")
        resource = resource.strip()
        if resource in seen:
            continue
        seen.add(resource)
        source = dict(item)
        source["resource"] = resource
        source.setdefault("id", "source-" + hashlib.sha256(resource.encode("utf-8")).hexdigest()[:12])
        source.setdefault("title", Path(resource.rstrip("/")).name or resource)
        normalized.append(source)
    return normalized


def read_source_metadata(content: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return frontmatter and its normalized sources, tolerating legacy fields."""
    try:
        post = frontmatter.loads(content)
        metadata = post.metadata if isinstance(post.metadata, dict) else {}
    except Exception:
        return {}, []
    sources = metadata.get("sources")
    if not sources and metadata.get("resource"):
        sources = [{"resource": metadata["resource"], "title": metadata.get("title", "Source")}]
    try:
        return metadata, normalize_sources(sources)
    except ValueError:
        return metadata, []


def _footer_text(sources: list[dict[str, Any]]) -> str:
    from core.config import BASE_PATH

    lines = ["## Sources", ""]
    for source in sources:
        raw_title = str(source.get("title") or source["resource"]).replace("\n", " ").strip()
        title = html.escape(raw_title, quote=False).replace("[", r"\[").replace("]", r"\]")
        resource = str(source["resource"]).replace("\n", " ").strip()
        if resource.startswith(("https://", "http://")):
            target = quote(resource, safe="/:?&=#%+@;$,!~*'-._")
            lines.append(f"- [{title}]({target})")
        elif resource.startswith("/raw/"):
            target = quote(resource, safe="/:%@+$,!~*'-._")
            lines.append(f"- [{title}]({BASE_PATH}{target})")
        else:
            lines.append(f"- {title} — `{resource.replace('`', '')}`")
    return "\n".join(lines)


def has_source_footer(content_or_tail: str) -> bool:
    """Whether the document ends in a distinct Sources/Quellen section."""
    matches = list(_SOURCE_HEADING.finditer(content_or_tail))
    if not matches:
        return False
    section = content_or_tail[matches[-1].end():].strip()
    section = re.sub(r"\A(?:---\s*)+", "", section).strip()
    return bool(re.search(r"(?m)^\s*[-*+]\s+\S", section))


def ensure_source_attribution(content: str, sources: Any = None) -> str:
    """Store OKF source metadata and render one clearly separated final footer."""
    metadata, existing = read_source_metadata(content)
    normalized = normalize_sources(sources) if sources is not None else existing
    if not normalized:
        # A caller explicitly supplying an empty source list clears both the
        # metadata and visible footer; omission preserves existing attribution.
        if sources is None:
            return content
        try:
            post = frontmatter.loads(content)
            post.metadata.pop("sources", None)
            content = frontmatter.dumps(post).rstrip()
        except Exception as exc:
            raise ValueError(f"Cannot update source frontmatter: {exc}") from exc
        matches = list(_SOURCE_HEADING.finditer(content))
        if matches and has_source_footer(content[matches[-1].start():]):
            content = re.sub(r"\n+---\s*\Z", "", content[:matches[-1].start()].rstrip()).rstrip()
        return content

    try:
        post = frontmatter.loads(content)
        post.metadata["sources"] = normalized
        content = frontmatter.dumps(post).rstrip()
    except Exception as exc:
        raise ValueError(f"Cannot update source frontmatter: {exc}") from exc

    # Replace an existing terminal citation section instead of accumulating copies.
    matches = list(_SOURCE_HEADING.finditer(content))
    if matches:
        last = matches[-1]
        if not content[last.end():].strip() or has_source_footer(content[last.start():]):
            content = re.sub(r"\n+---\s*\Z", "", content[:last.start()].rstrip()).rstrip()
    result = f"{content.rstrip()}\n\n---\n\n{_footer_text(normalized)}\n"
    # frontmatter serialization can reorder fields but attribution updates
    # must be stable when applied repeatedly.
    return result


def editor_source_lines(content: str) -> str:
    """Format sources as editable Markdown links or URI/path lines."""
    _metadata, sources = read_source_metadata(content)
    return "\n".join(
        f"[{source.get('title', source['resource'])}]({source['resource']})"
        if source.get("title") and source["title"] != source["resource"]
        else source["resource"]
        for source in sources
    )


def archive_ingest_source(filepath: str | Path, wiki: str, display_name: str | None = None) -> str:
    """Archive an original WebUI upload once and return its bundle resource path."""
    from core.config import RAW_DIR

    source = Path(filepath)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", source.name).strip("._") or "source.txt"
    from core.config import slugify_wiki
    destination_dir = RAW_DIR / slugify_wiki(wiki)
    destination_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destination = destination_dir / f"{stamp}-{safe_name}"
    suffix = 1
    while destination.exists():
        suffix += 1
        destination = destination_dir / f"{stamp}-{suffix}-{safe_name}"
    shutil.copy2(source, destination)
    return f"/raw/{wiki}/{destination.name}"


def extract_source_text(filepath: str | Path) -> str:
    """Extract readable text from supported uploads without modifying originals."""
    import subprocess

    source = Path(filepath)
    suffix = source.suffix.lower()
    if suffix == ".pdf":
        try:
            result = subprocess.run(
                ["pdftotext", str(source), "-"], check=True, capture_output=True,
                text=True, timeout=120,
            )
            text = result.stdout
        except (FileNotFoundError, subprocess.CalledProcessError):
            try:
                from pypdf import PdfReader
                text = "\n\n".join(page.extract_text() or "" for page in PdfReader(source).pages)
            except Exception as exc:
                raise ValueError(f"PDF text extraction failed: {exc}") from exc
        if not text.strip():
            raise ValueError("PDF contains no extractable text; OCR is required")
        return text
    if suffix == ".epub":
        try:
            from ebooklib import epub, ITEM_DOCUMENT
            from html import unescape
            book = epub.read_epub(str(source))
            parts: list[str] = []
            for item_id, _linear in book.spine:
                item = book.get_item_with_id(item_id)
                if item is None or item.get_type() != ITEM_DOCUMENT:
                    continue
                markup = item.get_content().decode("utf-8", errors="replace")
                markup = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", markup, flags=re.I | re.S)
                markup = re.sub(r"<br\s*/?>", "\n", markup, flags=re.I)
                markup = re.sub(r"</(p|div|h[1-6]|li|section|article|blockquote)>", "\n\n", markup, flags=re.I)
                text = unescape(re.sub(r"<[^>]+>", " ", markup))
                text = re.sub(r"[ \t]+", " ", text)
                text = re.sub(r"\n{3,}", "\n\n", text).strip()
                if text:
                    parts.append(text)
            if not parts:
                raise ValueError("EPUB contains no extractable text")
            return "\n\n".join(parts)
        except Exception as exc:
            raise ValueError(f"EPUB text extraction failed: {exc}") from exc
    return source.read_text(encoding="utf-8", errors="replace")


def _source_status(metadata: dict[str, Any], tail: str) -> tuple[str, int]:
    try:
        sources = normalize_sources(metadata.get("sources"))
    except ValueError:
        sources = []
    if not sources and metadata.get("resource"):
        try:
            sources = normalize_sources({"resource": metadata["resource"]})
        except ValueError:
            pass
    footer = has_source_footer(tail)
    if sources and footer:
        return "complete", len(sources)
    if sources:
        return "missing_footer", len(sources)
    if footer:
        return "missing_metadata", 0
    return "missing", 0


def list_pages_missing_sources(wiki: str = "all", *, limit: int = 100, offset: int = 0) -> dict[str, Any]:
    """Stream all selected bundles and return a bounded page of missing citations."""
    from core.config import list_wikis, wiki_path
    from core.paths import is_safe_bundle_file

    limit = min(max(int(limit), 1), 500)
    offset = max(int(offset), 0)
    selected = list_wikis(include_stats=False) if wiki in ("all", "__all__") else [{"slug": wiki}]
    items: list[dict[str, Any]] = []
    total = 0
    for wiki_record in selected:
        slug = str(wiki_record.get("slug", ""))
        if not slug:
            continue
        root = wiki_path(slug, create=False)
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.md")):
            if path.name in _SYSTEM_PAGES or any(part.startswith(".") for part in path.relative_to(root).parts):
                continue
            if not is_safe_bundle_file(path, root):
                continue
            try:
                with path.open("rb") as stream:
                    head = stream.read(65_536).decode("utf-8", errors="replace")
                    stream.seek(max(0, path.stat().st_size - 16_384))
                    tail = stream.read().decode("utf-8", errors="replace")
            except OSError:
                continue
            fm_match = re.match(r"\A---\s*\n(.*?)\n---(?:\s*\n|\Z)", head, re.DOTALL)
            metadata: dict[str, Any] = {}
            if fm_match:
                try:
                    import yaml
                    loaded = yaml.safe_load(fm_match.group(1))
                    metadata = loaded if isinstance(loaded, dict) else {}
                except Exception:
                    pass
            state, source_count = _source_status(metadata, tail)
            if state == "complete":
                continue
            if total >= offset and len(items) < limit:
                title = str(metadata.get("title") or path.stem.replace("-", " ").title())
                items.append({
                    "wiki": slug,
                    "slug": path.relative_to(root).with_suffix("").as_posix(),
                    "title": title,
                    "source_status": state,
                    "source_count": source_count,
                })
            total += 1
    return {"wiki": wiki, "total": total, "limit": limit, "offset": offset, "pages": items}
