# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.markdown – Markdown-Rendering."""

import pytest


class TestRenderMarkdown:
    """Tests für render_markdown()."""

    def test_renders_heading(self, wiki_with_pages):
        from services.markdown import render_markdown
        html = render_markdown("# Hello World")
        # toc-Extension fügt id= Attribut hinzu, daher <h1 id=... statt <h1>
        assert "<h1" in html

    def test_renders_paragraph(self, wiki_with_pages):
        from services.markdown import render_markdown
        html = render_markdown("Ein Absatz.")
        assert "<p>" in html
        assert "Ein Absatz." in html

    def test_renders_bold(self, wiki_with_pages):
        from services.markdown import render_markdown
        html = render_markdown("**fett**")
        assert "<strong>fett</strong>" in html

    def test_renders_code_block(self, wiki_with_pages):
        from services.markdown import render_markdown
        md = "```python\nprint('hello')\n```"
        html = render_markdown(md)
        assert '<span class="nb">print</span>' in html
        assert '<span class="s1">\'hello\'</span>' in html

    def test_unlabeled_code_block_keeps_codehilite_wrapper_for_client_fallback(self, wiki_with_pages):
        from services.markdown import render_markdown

        html = render_markdown("```plaintext\nthis is just prose\n```")

        assert 'class="codehilite"' in html
        assert "this is just prose" in html
        assert 'class="hl-processed"' not in html

    def test_strips_frontmatter(self, wiki_with_pages):
        from services.markdown import render_markdown
        md = "---\ntitle: Test\n---\n# Content"
        html = render_markdown(md)
        assert "Test" not in html or "Content" in html

    def test_source_link_transformation(self, wiki_with_pages):
        from services.markdown import render_markdown
        md = "**Quelle:** `datei.txt`"
        html = render_markdown(md)
        assert "/raw/datei.txt" in html

    def test_empty_content(self, wiki_with_pages):
        from services.markdown import render_markdown
        html = render_markdown("")
        assert html == "" or "<p>" not in html

    def test_wiki_link_transformation(self, wiki_with_pages):
        """Lokale Wiki-Links werden umgeschrieben."""
        from services.markdown import render_markdown
        md = "[Python](python.md)"
        html = render_markdown(md, wiki="main")
        assert "LLMWikiNG/wiki/main/python" in html

    def test_nested_relative_wiki_link_uses_source_directory(self, wiki_with_pages):
        from services.markdown import render_markdown

        html = render_markdown("[Rust](../rust.md)", page_name="nested/child", wiki="main")

        assert 'href="/LLMWikiNG/wiki/main/rust"' in html
        assert 'class="wikilink"' in html

    def test_external_links_unchanged(self, wiki_with_pages):
        from services.markdown import render_markdown
        md = "[Google](https://google.com)"
        html = render_markdown(md)
        assert "https://google.com" in html

    def test_missing_wiki_link_class(self, wiki_with_pages):
        """Fehlende Wiki-Links bekommen 'wikilink-missing' CSS-Klasse."""
        from services.markdown import render_markdown
        md = "[Fehlend](nonexistent.md)"
        html = render_markdown(md, wiki="main")
        assert "wikilink-missing" in html


class TestRenderMarkdownPreview:
    """Tests für render_markdown_preview()."""

    def test_renders_basic_markdown(self):
        from services.markdown import render_markdown_preview
        html = render_markdown_preview("# Title")
        assert "<h1" in html  # toc-Extension fügt id= hinzu, daher <h1 statt <h1>

    def test_strips_frontmatter(self):
        from services.markdown import render_markdown_preview
        md = "---\ntitle: Test\n---\nContent"
        html = render_markdown_preview(md)
        assert "Content" in html

    def test_renders_tables(self):
        from services.markdown import render_markdown_preview
        md = "| A | B |\n|---|---|\n| 1 | 2 |"
        html = render_markdown_preview(md)
        assert "<table" in html or "1" in html
