# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bounded, dependency-free EPUB text extraction for the free-threaded runtime."""

from __future__ import annotations

from html.parser import HTMLParser
import posixpath
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

_MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
_MAX_EXPANDED_BYTES = 512 * 1024 * 1024
_MAX_PACKAGE_BYTES = 2 * 1024 * 1024
_MAX_CHAPTER_BYTES = 16 * 1024 * 1024
_HTML_TYPES = {"application/xhtml+xml", "text/html", "application/xml"}


class _ChapterText(HTMLParser):
    """Extract readable chapter text without loading native XML extensions."""

    _SKIP = {"script", "style", "nav", "svg", "noscript"}
    _BLOCK = {"article", "blockquote", "br", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "section"}
    _VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip:
            if tag not in self._VOID:
                self._skip.append(tag)
            return
        if tag in self._SKIP:
            self._skip.append(tag)
        elif tag in self._BLOCK:
            self.parts.append("\n\n" if tag != "br" else "\n")

    def handle_endtag(self, tag: str) -> None:
        if self._skip:
            if tag in self._skip:
                self._skip.pop()
            return
        if tag in self._BLOCK and tag != "br":
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)

    def text(self) -> str:
        import re

        value = "".join(self.parts)
        value = re.sub(r"[ \t\f\v]+", " ", value)
        value = re.sub(r"\n[ \t]+", "\n", value)
        return re.sub(r"\n{3,}", "\n\n", value).strip()


def _safe_member_path(base: str, href: str) -> str:
    path = unquote(urlsplit(href).path)
    if not path or path.startswith(("/", "\\")) or "\\" in path:
        raise ValueError("EPUB contains an unsafe archive path")
    normalized = posixpath.normpath(posixpath.join(base, path))
    if normalized == ".." or normalized.startswith("../"):
        raise ValueError("EPUB contains a path outside the archive")
    return normalized


def extract_epub_text(filepath: str) -> str:
    """Read package manifest/spine and return bounded plain text in reading order."""
    try:
        with ZipFile(filepath) as archive:
            infos = archive.infolist()
            if sum(item.file_size for item in infos) > _MAX_EXPANDED_BYTES:
                raise ValueError("EPUB expanded content exceeds the safety limit")
            if sum(item.compress_size for item in infos) > _MAX_ARCHIVE_BYTES:
                raise ValueError("EPUB archive exceeds the safety limit")
            container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
            rootfile = next(
                (node for node in container.iter() if node.tag.endswith("rootfile")), None
            )
            package_path = _safe_member_path("", rootfile.attrib.get("full-path", "")) if rootfile is not None else ""
            if not package_path:
                raise ValueError("EPUB package document is missing")
            package_info = archive.getinfo(package_path)
            if package_info.file_size > _MAX_PACKAGE_BYTES:
                raise ValueError("EPUB package document exceeds the safety limit")
            package = ElementTree.fromstring(archive.read(package_path))
            base = posixpath.dirname(package_path)
            manifest = {}
            for item in package.iter():
                if item.tag.endswith("item") and item.attrib.get("id"):
                    manifest[item.attrib["id"]] = (
                        item.attrib.get("href", ""), item.attrib.get("media-type", "")
                    )
            spine = next((node for node in package.iter() if node.tag.endswith("spine")), None)
            if spine is None:
                raise ValueError("EPUB reading order is missing")

            parts: list[str] = []
            for ref in spine:
                if not ref.tag.endswith("itemref"):
                    continue
                entry = manifest.get(ref.attrib.get("idref", ""))
                if entry is None or entry[1].lower() not in _HTML_TYPES:
                    continue
                member_path = _safe_member_path(base, entry[0])
                info = archive.getinfo(member_path)
                if info.file_size > _MAX_CHAPTER_BYTES:
                    raise ValueError("EPUB chapter exceeds the safety limit")
                parser = _ChapterText()
                parser.feed(archive.read(member_path).decode("utf-8", errors="replace"))
                text = parser.text()
                if text:
                    parts.append(text)
            if not parts:
                raise ValueError("EPUB contains no extractable text")
            return "\n\n".join(parts)
    except (BadZipFile, KeyError, ElementTree.ParseError, OSError) as exc:
        raise ValueError(f"EPUB text extraction failed: {exc}") from exc
