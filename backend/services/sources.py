# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared source metadata, readable citation footer, and missing-source audit."""

from __future__ import annotations

import hashlib
import html
import ipaddress
import re
import shutil
import socket
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

import frontmatter

_SOURCE_HEADING = re.compile(r"(?im)^##\s+(?:sources|quellen)\s*$")
_SYSTEM_PAGES = {"index.md", "log.md", "ingestlater.md"}
_MAX_WEB_SOURCE_BYTES = 12 * 1024 * 1024


class _ReadableHTML(HTMLParser):
    """Small dependency-free HTML-to-Markdown extractor for article sources."""

    _BLOCKS = {"article", "blockquote", "br", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "section", "tr"}
    _SKIP = {"aside", "button", "footer", "form", "header", "iframe", "nav", "noscript", "script", "style", "svg"}
    _VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self._title_depth = 0
        self._skip_depth = 0
        self._links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        if self._skip_depth:
            if tag not in self._VOID:
                self._skip_depth += 1
            return
        if tag in self._SKIP:
            self._skip_depth = 1
            return
        if tag == "title":
            self._title_depth += 1
            return
        if tag in self._BLOCKS:
            self.parts.append("\n\n")
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("#" * int(tag[1]) + " ")
        elif tag == "li":
            self.parts.append("- ")
        elif tag == "a":
            href = attrs_dict.get("href")
            self._links.append(href or "")

    def handle_endtag(self, tag: str) -> None:
        if self._skip_depth:
            if tag not in self._VOID:
                self._skip_depth -= 1
            return
        if tag == "title" and self._title_depth:
            self._title_depth -= 1
            return
        if tag == "a" and self._links:
            href = self._links.pop()
            if href.startswith(("http://", "https://")):
                self.parts.append(f" ({href})")
        if tag in self._BLOCKS:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._title_depth:
            self.title_parts.append(data)
        else:
            self.parts.append(data)


def _validate_web_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("URL must be an absolute HTTP or HTTPS address without embedded credentials")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)}
    except OSError as exc:
        raise ValueError(f"Could not resolve website host: {exc}") from exc
    if not addresses:
        raise ValueError("Website host has no usable address")
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise ValueError("Website URL resolves to a non-routable address")
    return parsed.geturl()


class _SafeRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_web_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_webpage(url: str) -> dict[str, Any]:
    """Fetch a public web page with bounded size, safe redirects, and readable extraction."""
    safe_url = _validate_web_url(url)
    request = Request(
        safe_url,
        headers={"User-Agent": "LLMWikiNG/1.0 (+https://github.com/ZeroDot1/LLMWikiNG)", "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1"},
    )
    opener = build_opener(_SafeRedirects())
    with opener.open(request, timeout=20) as response:
        final_url = _validate_web_url(response.geturl())
        content_type = response.headers.get_content_type().lower()
        if content_type not in {"text/html", "application/xhtml+xml", "text/plain", "text/markdown"}:
            raise ValueError(f"Unsupported website content type: {content_type}")
        raw_bytes = response.read(_MAX_WEB_SOURCE_BYTES + 1)
        if len(raw_bytes) > _MAX_WEB_SOURCE_BYTES:
            raise ValueError("Website response exceeds the 12 MiB ingest limit")
        charset = response.headers.get_content_charset() or "utf-8"
    markup = raw_bytes.decode(charset, errors="replace")
    if content_type in {"text/html", "application/xhtml+xml"}:
        parser = _ReadableHTML()
        parser.feed(markup)
        title = re.sub(r"\s+", " ", " ".join(parser.title_parts)).strip()
        readable = "".join(parser.parts)
        readable = re.sub(r"[ \t]+", " ", readable)
        readable = re.sub(r"\n[ \t]+", "\n", readable)
        readable = re.sub(r"\n{3,}", "\n\n", readable).strip()
    else:
        title = ""
        readable = markup.strip()
    if not readable:
        raise ValueError("Website page contains no readable text")
    return {
        "url": final_url,
        "title": title or urlsplit(final_url).hostname or final_url,
        "content": readable,
        "raw_bytes": raw_bytes,
        "content_type": content_type,
    }


def build_ingest_sources_json(requested_url: str, final_url: str, title: str, archive_resource: str) -> str:
    """Serialize both the cited website URL and immutable archived response."""
    import json

    sources = [{"title": title or final_url, "resource": requested_url}]
    if final_url != requested_url:
        sources.append({"title": f"Redirected page: {title or final_url}", "resource": final_url})
    sources.append({"title": f"Archived copy: {title or final_url}", "resource": archive_resource})
    return json.dumps(sources, ensure_ascii=False)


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


def _explicit_source_fields(value: Any) -> dict[str, set[str]]:
    """Return fields the caller actually supplied for each resource.

    ``normalize_sources`` adds convenience defaults such as an ID and title.
    Those defaults must not overwrite richer OKF source metadata when the
    editor submits its simple one-source-per-line representation.
    """
    if isinstance(value, dict):
        items = [value]
    elif isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = []
        for line in value.splitlines():
            line = line.strip().lstrip("-• ").strip()
            if not line:
                continue
            md_link = re.fullmatch(r"\[([^]]+)\]\(([^)]+)\)", line)
            items.append(
                {"title": md_link.group(1).strip(), "resource": md_link.group(2).strip()}
                if md_link else {"resource": line}
            )
    else:
        return {}

    fields_by_resource: dict[str, set[str]] = {}
    for item in items:
        if isinstance(item, str):
            resource = item.strip()
            fields = {"resource"}
        elif isinstance(item, dict) and isinstance(item.get("resource"), str):
            resource = item["resource"].strip()
            fields = set(item)
        else:
            continue
        if resource:
            fields_by_resource.setdefault(resource, fields)
    return fields_by_resource


def read_source_metadata(content: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return frontmatter and its normalized sources, tolerating legacy fields."""
    try:
        from services.okf import load_okf_frontmatter
        post = load_okf_frontmatter(content)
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
        last_modified = source.get("last_modified")
        date_label = f" — Last modified: `{str(last_modified).replace('`', '')}`" if last_modified is not None else ""
        if resource.startswith(("https://", "http://")):
            target = quote(resource, safe="/:?&=#%+@;$,!~*'-._")
            lines.append(f"- [{title}]({target}){date_label}")
        elif resource.startswith("/raw/"):
            target = quote(resource, safe="/:%@+$,!~*'-._")
            lines.append(f"- [{title}]({BASE_PATH}{target}){date_label}")
        else:
            lines.append(f"- {title} — `{resource.replace('`', '')}`{date_label}")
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
    if sources is None:
        normalized = existing
    else:
        incoming = normalize_sources(sources)
        explicit_fields = _explicit_source_fields(sources)
        existing_by_resource = {source["resource"]: source for source in existing}
        normalized = []
        for source in incoming:
            previous = existing_by_resource.get(source["resource"])
            if previous is None:
                normalized.append(source)
                continue
            merged = dict(previous)
            fields = explicit_fields.get(source["resource"], set(source))
            for field in fields:
                if field in source:
                    merged[field] = source[field]
            normalized.append(merged)
    if not normalized:
        # A caller explicitly supplying an empty source list clears both the
        # metadata and visible footer; omission preserves existing attribution.
        if sources is None:
            return content
        try:
            from services.okf import load_okf_frontmatter
            post = load_okf_frontmatter(content)
            post.metadata.pop("sources", None)
            content = frontmatter.dumps(post).rstrip()
        except Exception as exc:
            raise ValueError(f"Cannot update source frontmatter: {exc}") from exc
        matches = list(_SOURCE_HEADING.finditer(content))
        if matches and has_source_footer(content[matches[-1].start():]):
            content = re.sub(r"\n+---\s*\Z", "", content[:matches[-1].start()].rstrip()).rstrip()
        return content

    try:
        from services.okf import load_okf_frontmatter
        post = load_okf_frontmatter(content)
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
    archive_name = Path(display_name).name if display_name else source.name
    archive_suffix = source.suffix.lower()
    archive_stem = Path(archive_name).stem if Path(archive_name).suffix else archive_name
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", archive_stem).strip("._") or "source"
    safe_suffix = archive_suffix if re.fullmatch(r"\.[A-Za-z0-9]{1,10}", archive_suffix) else ".bin"
    safe_name = f"{safe_stem}{safe_suffix}"
    from core.config import slugify_wiki
    destination_dir = RAW_DIR / slugify_wiki(wiki)
    destination_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destination = destination_dir / f"{stamp}-{uuid4().hex[:8]}-{safe_name}"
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
    if suffix in {".html", ".htm", ".xhtml"}:
        markup = source.read_text(encoding="utf-8", errors="replace")
        parser = _ReadableHTML()
        parser.feed(markup)
        title = re.sub(r"\s+", " ", " ".join(parser.title_parts)).strip()
        readable = "".join(parser.parts)
        readable = re.sub(r"[ \t]+", " ", readable)
        readable = re.sub(r"\n[ \t]+", "\n", readable)
        readable = re.sub(r"\n{3,}", "\n\n", readable).strip()
        if not readable:
            raise ValueError("HTML source contains no readable text")
        return f"# {title}\n\n{readable}" if title else readable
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


def list_pages_missing_sources(
    wiki: str = "all", *, limit: int = 100, offset: int = 0,
    include_complete: bool = False,
) -> dict[str, Any]:
    """Return a bounded citation audit; optionally include every complete page."""
    from core.config import list_wikis, wiki_path
    from core.paths import is_safe_bundle_file

    limit = min(max(int(limit), 1), 500)
    offset = max(int(offset), 0)
    selected = list_wikis(include_stats=False) if wiki in ("all", "__all__") else [{"slug": wiki}]
    items: list[dict[str, Any]] = []
    total = 0
    scanned_total = 0
    status_counts: dict[str, int] = {}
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
                    from services.okf import load_okf_yaml
                    loaded = load_okf_yaml(fm_match.group(1))
                    metadata = loaded if isinstance(loaded, dict) else {}
                except Exception:
                    pass
            state, source_count = _source_status(metadata, tail)
            try:
                source_records = normalize_sources(metadata.get("sources"))
            except ValueError:
                source_records = []
            if not source_records and metadata.get("resource"):
                try:
                    source_records = normalize_sources({"resource": metadata["resource"]})
                except ValueError:
                    source_records = []
            scanned_total += 1
            status_counts[state] = status_counts.get(state, 0) + 1
            if state == "complete" and not include_complete:
                continue
            if total >= offset and len(items) < limit:
                title = str(metadata.get("title") or path.stem.replace("-", " ").title())
                items.append({
                    "wiki": slug,
                    "slug": path.relative_to(root).with_suffix("").as_posix(),
                    "title": title,
                    "source_status": state,
                    "source_count": source_count,
                    "sources": source_records,
                })
            total += 1
    return {
        "wiki": wiki,
        "total": total,
        "scanned_total": scanned_total,
        "status_counts": status_counts,
        "include_complete": include_complete,
        "limit": limit,
        "offset": offset,
        "pages": items,
    }
