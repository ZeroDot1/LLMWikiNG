# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLMWikiNG – Markdown-Rendering mit OKF-Wikilink-Erweiterung.

Portiert aus llmWiki.py: transformiert lokale Markdown-Links zu /wiki/<slug>
und markiert fehlende Ziele als 'wikilink-missing'.
"""

import os
import re
from urllib.parse import quote, urlsplit

import markdown
from markdown.extensions import Extension
from markdown.treeprocessors import Treeprocessor

from core.config import BASE_PATH

MD_EXTENSIONS = [
    "extra",
    "codehilite",
    "sane_lists",
    "smarty",
    "toc",
    "fenced_code",
]


class OKFLinkTreeprocessor(Treeprocessor):
    def __init__(self, md, pages_by_path, source_path="", wiki="main", bundle_root=None):
        super().__init__(md)
        self.pages_by_path = pages_by_path
        self.source_path = source_path
        self.wiki = wiki
        self.bundle_root = bundle_root

    def run(self, root):
        from services.okf import resolve_bundle_reference

        from pathlib import Path
        for el in root.iter():
            attribute = "href" if el.tag == "a" else "src" if el.tag == "img" else None
            if not attribute:
                continue
            href = el.get(attribute, "")
            parsed = urlsplit(href)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            clean_href = resolve_bundle_reference(href, self.source_path, bundle_root=self.bundle_root)
            if clean_href is None:
                continue
            if clean_href.lower().endswith(".md"):
                concept_id = self.pages_by_path.get(clean_href)
                exists = concept_id is not None
                concept_id = concept_id or re.sub(r"\.md$", "", clean_href, flags=re.IGNORECASE)
                encoded_id = "/".join(quote(part, safe="") for part in concept_id.split("/"))
                el.set("href", f"{BASE_PATH}/wiki/{self.wiki}/{encoded_id}" + (f"#{parsed.fragment}" if parsed.fragment else ""))
                el.set("class", "wikilink" if exists else "wikilink-missing")
                continue

            asset = (Path(self.bundle_root) / clean_href).resolve()
            root_path = Path(self.bundle_root).resolve()
            if not asset.is_relative_to(root_path) or not asset.is_file():
                continue
            encoded_path = "/".join(quote(part, safe="") for part in clean_href.split("/"))
            el.set(attribute, f"{BASE_PATH}/wiki/{self.wiki}/assets/{encoded_path}")
        return root


class LLMWikiLinkExtension(Extension):
    """Wandelt lokale Markdown-Links um und prüft ihre Existenz."""

    def __init__(self, page_name=None, wiki="main"):
        super().__init__()
        self.page_name = page_name
        self.wiki = wiki

    def extendMarkdown(self, md):
        # The wiki page service already maintains an invalidation-aware list.
        # Reuse it instead of recursively walking the entire wiki on every
        # Markdown render (which otherwise scales linearly with page count).
        from services.wiki import get_all_wiki_pages

        pages = get_all_wiki_pages(self.wiki)
        pages_by_path = {page["bundle_path"]: page.get("concept_id", page["slug"]) for page in pages}
        normalized_page = str(self.page_name or "").lower().replace("\\", "/").replace(" ", "-").replace("_", "-")
        source_path = next(
            (page["bundle_path"] for page in pages if page["slug"] == normalized_page or page.get("concept_id") == self.page_name),
            f"{self.page_name}.md" if self.page_name else "",
        )
        from core.config import wiki_path
        md.treeprocessors.register(
            OKFLinkTreeprocessor(md, pages_by_path, source_path, self.wiki, wiki_path(self.wiki)),
            "okf_links", 15,
        )


def render_markdown(text: str, page_name: str | None = None, wiki: str = "main") -> str:
    """Wandelt Markdown in HTML um, mit angepassten Wikilinks."""
    text = re.sub(r"^---.*?---\s*", "", text, flags=re.DOTALL)
    text = re.sub(r"\*\*Quelle:\*\*\s*`([^`]+)`", r"**Quelle:** [\1](/raw/\1)", text)

    ext = LLMWikiLinkExtension(page_name, wiki)

    html = markdown.markdown(
        text,
        extensions=MD_EXTENSIONS + [ext],
        extension_configs={
            "toc": {
                "marker": "[TOC]",
                "permalink": True,
            },
        },
    )

    html = re.sub(r"<p>\s*</p>", "", html)

    # Transform inline hashtags outside HTML tags into clickable tag links
    def _replace_hashtag_node(match):
        full_match = match.group(0)
        tag_name = match.group(1)
        from services.tags import normalize_tag
        norm_tag = normalize_tag(tag_name)
        if not norm_tag:
            return full_match
        prefix = full_match[:full_match.find('#')]
        return f'{prefix}<a href="{BASE_PATH}/tags?wiki={wiki}&tag={norm_tag}" class="inline-tag-link text-primary font-medium hover:underline font-mono text-xs bg-primary-subtle px-1.5 py-0.5 rounded">#{tag_name}</a>'

    # Match hashtags not inside HTML tags/attributes
    html = re.sub(
        r'(?<![/\w&="])\b(?:^|\s)#([a-zA-ZäöüßÄÖÜ][a-zA-ZäöüßÄÖÜ0-9_-]{1,30})\b(?![^<]*>)',
        _replace_hashtag_node,
        html,
    )

    return html


ALLOWED_TAGS = [
    "p", "br", "strong", "em", "u", "s", "sub", "sup", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "code", "pre", "a", "img", "table", "thead", "tbody",
    "tr", "th", "td", "hr", "span", "div", "details", "summary",
]
ALLOWED_ATTRS = {
    "a": ["href", "title", "rel", "class", "target"],
    "img": ["src", "alt", "title", "class", "width", "height"],
    "*": ["class", "id"],
}
ALLOWED_PROTOCOLS = ["http", "https", "mailto"]


def sanitize_html(html: str) -> str:
    """Sanitizes rendered HTML to prevent XSS attacks."""
    try:
        import bleach
        return bleach.clean(
            html,
            tags=ALLOWED_TAGS,
            attributes=ALLOWED_ATTRS,
            protocols=ALLOWED_PROTOCOLS,
            strip=True,
        )
    except ImportError:
        # Fallback: remove dangerous script/iframe tags via regex if bleach is not installed
        clean = re.sub(r"(?i)<script\b[^<]*(?:(?!</script>)<[^<]*)*</script>", "", html)
        clean = re.sub(r"(?i)<iframe\b[^<]*(?:(?!</iframe>)<[^<]*)*</iframe>", "", clean)
        clean = re.sub(r"(?i)on\w+\s*=\s*\"[^\"]*\"", "", clean)
        clean = re.sub(r"(?i)on\w+\s*=\s*'[^']*'", "", clean)
        return clean


def render_markdown_preview(text: str) -> str:
    """Vorschau-Rendering ohne Wikilink-Umschreibung (für Editor-Preview), sanitized."""
    text = re.sub(r"^---.*?---\s*", "", text, flags=re.DOTALL)
    raw = markdown.markdown(
        text,
        extensions=["toc", "tables", "fenced_code", "codehilite"],
        extension_configs={
            "toc": {
                "marker": "[TOC]",
                "permalink": True,
            },
        },
    )
    return sanitize_html(raw)
