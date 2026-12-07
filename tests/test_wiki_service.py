# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.wiki – Wiki-Dateisystem-Operationen."""

import pytest


class TestChunkContent:
    def test_splits_single_oversized_paragraph_without_losing_words(self):
        from services.wiki import chunk_content

        text = " ".join(f"word{index}" for index in range(120))
        chunks = chunk_content(text, "Long document", max_chars=64, min_chunk=20)

        assert len(chunks) > 1
        assert all(len(body) <= 64 for _, body in chunks)
        assert " ".join(body for _, body in chunks).split() == text.split()

    def test_splits_unbroken_text_and_clamps_invalid_limit(self):
        from services.wiki import chunk_content

        text = "x" * 101
        chunks = chunk_content(text, "Unbroken", max_chars=25)

        assert all(len(body) <= 25 for _, body in chunks)
        assert "".join(body for _, body in chunks) == text
        assert chunk_content("long enough", "Small limit", max_chars=0)


def test_index_summary_uses_article_text_instead_of_import_placeholder():
    from services.wiki import _is_import_boilerplate, _markdown_summary

    content = """---
type: Reference
description: Ingested source from imported-file.md
---
# Section 1

The HTML parser constructs a document tree from the input token stream.

## Details
More text.
"""
    assert _is_import_boilerplate("Ingested source from imported-file.md")
    assert _markdown_summary(content, "Fallback") == (
        "The HTML parser constructs a document tree from the input token stream."
    )


class TestSlugifyPath:
    """Tests für slugify_path()."""

    def test_simple_name(self):
        from services.wiki import slugify_path
        assert slugify_path("MyPage") == "mypage"

    def test_with_spaces(self):
        from services.wiki import slugify_path
        assert slugify_path("My Page Name") == "my-page-name"

    def test_with_underscores(self):
        from services.wiki import slugify_path
        assert slugify_path("my_page") == "my-page"

    def test_removes_md_extension(self):
        from services.wiki import slugify_path
        assert slugify_path("page.md") == "page"

    def test_backslash_to_slash(self):
        from services.wiki import slugify_path
        assert slugify_path("sub\\page") == "sub/page"

    def test_mixed_case(self):
        from services.wiki import slugify_path
        assert slugify_path("MyPage") == "mypage"


class TestSlugifyGerman:
    """Tests für slugify_german()."""

    def test_umlauts(self):
        from services.wiki import slugify_german
        assert slugify_german("Übergrößen") == "uebergroessen"

    def test_ss(self):
        from services.wiki import slugify_german
        assert slugify_german("Straße") == "strasse"

    def test_special_chars_to_hyphens(self):
        from services.wiki import slugify_german
        assert slugify_german("Hello World!") == "hello-world"

    def test_consecutive_hyphens_collapsed(self):
        from services.wiki import slugify_german
        assert slugify_german("a---b") == "a-b"

    def test_strip_hyphens(self):
        from services.wiki import slugify_german
        assert slugify_german("-test-") == "test"


class TestExtractLinks:
    """Tests für extract_links_from_content()."""

    def test_simple_links(self):
        from services.wiki import extract_links_from_content
        content = "[Seite](./page.md) und [Andere](other.md)"
        links = extract_links_from_content(content)
        assert "page" in links
        assert "other" in links

    def test_wiki_links_and_aliases(self):
        from services.wiki import extract_links_from_content

        links = extract_links_from_content(
            "[[Target Page]] [[target_page|Readable label]] [[section#part]] [[#local-anchor]]"
        )

        assert links == ["target-page", "target-page", "section"]

    def test_ignores_external_links(self):
        from services.wiki import extract_links_from_content
        content = "[Google](https://google.com) und [Local](local.md)"
        links = extract_links_from_content(content)
        assert len(links) == 1
        assert "local" in links

    def test_ignores_anchors(self):
        from services.wiki import extract_links_from_content
        content = "[Link](#section)"
        links = extract_links_from_content(content)
        assert links == []

    def test_ignores_mailto(self):
        from services.wiki import extract_links_from_content
        content = "[Email](mailto:test@test.com)"
        links = extract_links_from_content(content)
        assert links == []

    def test_frontmatter_excluded(self):
        from services.wiki import extract_links_from_content
        content = "---\ntitle: Test\n---\n[Link](./page.md)"
        links = extract_links_from_content(content)
        assert "page" in links

    def test_absolute_paths(self):
        from services.wiki import extract_links_from_content
        content = "[Link](/path/to/page.md)"
        links = extract_links_from_content(content)
        assert "path/to/page" in links

    def test_no_links(self):
        from services.wiki import extract_links_from_content
        content = "Kein Link hier, nur Text."
        links = extract_links_from_content(content)
        assert links == []

    def test_empty_content(self):
        from services.wiki import extract_links_from_content
        links = extract_links_from_content("")
        assert links == []

    def test_resolves_okf_relative_and_bundle_root_links(self):
        from services.wiki import extract_links_from_content

        content = "[Sibling](other.md) [Root](/tables/orders.md) [Parent](../shared.md)"
        links = extract_links_from_content(content, "playbooks/incident.md")

        assert links == ["playbooks/other", "tables/orders", "shared"]

    def test_does_not_resolve_links_outside_bundle(self):
        from services.wiki import extract_links_from_content

        links = extract_links_from_content("[Outside](../../../secret.md)", "playbooks/nested/topic.md")

        assert links == []

    def test_exact_link_paths_preserve_case_and_spaces(self):
        from services.wiki import extract_link_paths_from_content

        links = extract_link_paths_from_content(
            "[Target](<../API Reference/HTTP 2.md>)", "guides/Intro.md"
        )
        assert links == ["API Reference/HTTP 2.md"]


class TestReadWikiFile:
    """Tests für read_wiki_file()."""

    def test_read_existing_file(self, wiki_with_pages):
        from services.wiki import read_wiki_file
        data = read_wiki_file("python.md", "main")
        assert data is not None
        assert "Python" in data["content"]
        assert data["name"] == "python"
        assert data["filename"] == "python.md"
        assert data["wiki"] == "main"

    def test_read_exact_case_sensitive_okf_concept_id(self, wiki_with_pages):
        from core.config import wiki_path
        from services.wiki import read_wiki_file

        root = wiki_path("main")
        target = root / "API Reference" / "HTTP 2.md"
        target.parent.mkdir(parents=True)
        target.write_text("---\ntype: Reference\n---\n# HTTP 2\n", encoding="utf-8")

        result = read_wiki_file("API Reference/HTTP 2.md", "main")
        assert result is not None
        assert result["concept_id"] == "API Reference/HTTP 2"
        assert result["bundle_path"] == "API Reference/HTTP 2.md"

    def test_read_nonexistent_file(self, wiki_with_pages):
        from services.wiki import read_wiki_file
        assert read_wiki_file("nonexistent.md", "main") is None

    def test_read_auto_adds_md_extension(self, wiki_with_pages):
        from services.wiki import read_wiki_file
        data = read_wiki_file("python", "main")
        assert data is not None

    def test_read_returns_modified_date(self, wiki_with_pages):
        from services.wiki import read_wiki_file
        from datetime import datetime
        data = read_wiki_file("python.md", "main")
        assert isinstance(data["modified"], datetime)


class TestGetAllWikiPages:
    """Tests für get_all_wiki_pages()."""

    def test_lists_pages(self, wiki_with_pages):
        from services.wiki import get_all_wiki_pages
        pages = get_all_wiki_pages("main")
        slugs = [p["slug"] for p in pages]
        assert "python" in slugs
        assert "rust" in slugs
        assert "trail" in slugs

    def test_excludes_system_pages(self, wiki_with_pages):
        from services.wiki import get_all_wiki_pages
        pages = get_all_wiki_pages("main")
        slugs = [p["slug"] for p in pages]
        assert "index" not in slugs
        assert "log" not in slugs
        assert "ingestlater" not in slugs

    def test_get_wiki_trails_reads_only_trail_concepts(self, tmp_project, monkeypatch):
        from pathlib import Path
        import services.wiki as wiki

        root = tmp_project / "wikis" / "main"
        (root / "concept.md").write_text("# Concept\n", encoding="utf-8")
        (root / "learning-path.md").write_text(
            "---\ntype: Trail\ntitle: Learning Path\n---\n\n## Path\n\n[Concept](./concept.md)\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(wiki, "get_all_wiki_pages", lambda _wiki: [
            {"slug": "concept", "title": "Concept", "type": "concept"},
            {"slug": "learning-path", "title": "Learning Path", "type": "trail"},
        ])

        read_paths = []
        original_read_text = Path.read_text

        def tracked_read_text(path, *args, **kwargs):
            if path.parent == root:
                read_paths.append(path.name)
            return original_read_text(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", tracked_read_text)
        trails = wiki.get_wiki_trails("main")

        assert read_paths == ["learning-path.md"]
        assert trails == [{
            "slug": "learning-path",
            "title": "Learning Path",
            "path": [("Concept", "./concept")],
        }]

    def test_page_metadata(self, wiki_with_pages):
        from services.wiki import get_all_wiki_pages
        pages = get_all_wiki_pages("main")
        python_page = next(p for p in pages if p["slug"] == "python")
        assert python_page["title"] == "Python Programmiersprache"
        assert python_page["type"] == "concept"
        assert python_page["wiki"] == "main"

    def test_empty_wiki(self, tmp_project):
        from services.wiki import get_all_wiki_pages
        pages = get_all_wiki_pages("main")
        assert pages == []


class TestIsTextFile:
    """Tests für is_text_file()."""

    @pytest.mark.parametrize("filename", [
        "test.md", "test.txt", "test.json", "test.sh", "test.yaml",
        "test.yml", "test.py", "test.html", "test.css", "test.ini",
        "test.conf", "noext",
    ])
    def test_text_files(self, filename):
        from services.wiki import is_text_file
        assert is_text_file(filename) is True

    @pytest.mark.parametrize("filename", [
        "test.pdf", "test.exe", "test.png", "test.jpg", "test.zip",
    ])
    def test_non_text_files(self, filename):
        from services.wiki import is_text_file
        assert is_text_file(filename) is False


class TestGetPendingFiles:
    """Tests für get_pending_files()."""

    def test_returns_pending_files(self, raw_files):
        from services.wiki import get_pending_files
        files = get_pending_files()
        names = [f["name"] for f in files]
        assert "test_doc.txt" in names
        assert "another_file.md" in names

    def test_empty_when_no_raw(self, tmp_project):
        from services.wiki import get_pending_files
        assert get_pending_files() == []

    def test_file_metadata(self, raw_files):
        from services.wiki import get_pending_files
        files = get_pending_files()
        for f in files:
            assert "name" in f
            assert "size_formatted" in f
            assert "mtime_formatted" in f

    def test_api_queue_files_are_unique_and_filtered_by_wiki(self, raw_files):
        from services.wiki import get_pending_files

        raw_dir = raw_files / "raw"
        alpha = raw_dir / ("pending__alpha__" + "a" * 32 + "__same-name.txt")
        beta = raw_dir / ("pending__beta__" + "b" * 32 + "__same-name.txt")
        alpha.write_text("alpha source", encoding="utf-8")
        beta.write_text("beta source", encoding="utf-8")

        assert [(item["wiki"], item["source_name"]) for item in get_pending_files("alpha")] == [
            ("alpha", "same-name.txt"),
        ]
        assert [(item["wiki"], item["source_name"]) for item in get_pending_files("beta")] == [
            ("beta", "same-name.txt"),
        ]
        assert {item["wiki"] for item in get_pending_files("all")} == {"alpha", "beta", "main"}

    def test_excludes_raw_file_referenced_by_a_wiki_page(self, raw_files):
        from pathlib import Path
        from services.wiki import find_wiki_slug_for_raw, get_pending_files

        wiki_root = Path(raw_files) / "wikis" / "main"
        (wiki_root / "ingested-source.md").write_text(
            "---\ntype: Concept\nsource: test_doc.txt\n---\n# Imported source\n",
            encoding="utf-8",
        )

        assert find_wiki_slug_for_raw("test_doc.txt") == "ingested-source"
        assert [item["name"] for item in get_pending_files()] == ["another_file.md"]

    def test_indexes_wiki_sources_once_per_pending_scan(self, raw_files, monkeypatch):
        import services.wiki as wiki_service

        original_wiki_path = wiki_service.wiki_path
        calls = 0

        def count_wiki_path(*args, **kwargs):
            nonlocal calls
            calls += 1
            return original_wiki_path(*args, **kwargs)

        monkeypatch.setattr(wiki_service, "wiki_path", count_wiki_path)
        wiki_service.get_pending_files()

        assert calls == 1


class TestGetRecentLogs:
    """Tests für get_recent_logs()."""

    def test_parses_log_entries(self, wiki_with_pages):
        from services.wiki import get_recent_logs
        logs = get_recent_logs("main", limit=10)
        assert len(logs) > 0
        # get_recent_logs iteriert rückwärts durch die Sektionen;
        # der erste Eintrag ist der älteste (2025-01-10), nicht der neueste.
        dates = [log["date"] for log in logs]
        assert "2025-01-15" in dates
        assert "2025-01-10" in dates

    def test_respects_limit(self, wiki_with_pages):
        from services.wiki import get_recent_logs
        logs = get_recent_logs("main", limit=1)
        assert len(logs) <= 1

    def test_empty_when_no_log(self, tmp_project):
        from services.wiki import get_recent_logs
        assert get_recent_logs("main") == []


class TestGetWikiStats:
    """Tests für get_wiki_stats()."""

    def test_returns_stats(self, wiki_with_pages):
        from services.wiki import get_wiki_stats
        stats = get_wiki_stats("main")
        assert stats["page_count"] >= 3  # python, rust, trail
        assert stats["word_count"] > 0

    def test_empty_wiki(self, tmp_project):
        from services.wiki import get_wiki_stats
        stats = get_wiki_stats("main")
        assert stats["page_count"] == 0
        assert stats["word_count"] == 0

    def test_word_count_streaming_preserves_whitespace_tokenization(self, tmp_project):
        from services.wiki import get_wiki_stats, wiki_path

        root = wiki_path("main")
        (root / "words.md").write_text("  alpha\tbeta\n\ngamma\r\ndelta  ", encoding="utf-8")
        (root / "index.md").write_text("excluded system page", encoding="utf-8")

        stats = get_wiki_stats("main")

        assert stats["word_count"] == 4
        assert stats["page_count"] == 1

    def test_raw_and_export_not_double_counted_across_wikis(self, tmp_project):
        import services.wiki as wiki_svc
        from services.wiki import get_wiki_stats, get_global_storage_counts, wiki_path

        # Datei im Wiki-spezifischen raw/main und eine lose Datei in raw/
        (wiki_svc.RAW_DIR / "main").mkdir(parents=True, exist_ok=True)
        (wiki_svc.RAW_DIR / "main" / "source_a.md").write_text("a", encoding="utf-8")
        (wiki_svc.RAW_DIR / "loose.md").write_text("loose", encoding="utf-8")
        wiki_svc.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        (wiki_svc.EXPORT_DIR / "report.pdf").write_bytes(b"%PDF")

        # Zweites Wiki ohne eigenes raw/<wiki>- oder export/<wiki>-Verzeichnis
        wiki_path("other")
        stats_main = get_wiki_stats("main")
        stats_other = get_wiki_stats("other")
        assert stats_main["raw_count"] == 1
        assert stats_other["raw_count"] == 0
        assert stats_other["export_count"] == 0

        global_counts = get_global_storage_counts()
        assert global_counts["raw_count"] == 2
        assert global_counts["export_count"] == 1


def test_page_scan_callback_receives_matching_page_bodies(tmp_project):
    from services.wiki import scan_wiki_pages, wiki_path

    root = wiki_path("main")
    (root / "one.md").write_text("---\ntype: Reference\n---\n# One\nBody one", encoding="utf-8")
    (root / "nested").mkdir()
    (root / "nested" / "two.md").write_text("---\ntype: Concept\n---\n# Two\nBody two", encoding="utf-8")

    contents = {}
    pages = scan_wiki_pages(
        "main",
        on_page_content=lambda page, body: contents.__setitem__(page["slug"], body),
    )

    assert {page["slug"] for page in pages} == {"one", "nested/two"}
    assert contents["one"].endswith("Body one")
    assert contents["nested/two"].endswith("Body two")


def test_catalog_discovers_only_markdown_concepts_by_default(tmp_project):
    from services.wiki import scan_wiki_pages, wiki_path

    root = wiki_path("main")
    (root / "valid.md").write_text(
        "---\ntype: Vendor-Specific\ntitle: Valid concept\n---\n# Valid\n",
        encoding="utf-8",
    )
    (root / "plain.md").write_text("# Plain markdown\nNo type metadata.\n", encoding="utf-8")
    (root / "missing-type.md").write_text("---\ntitle: Missing type\n---\nBody\n", encoding="utf-8")
    (root / "empty-type.md").write_text("---\ntype: ''\n---\nBody\n", encoding="utf-8")

    concepts = scan_wiki_pages("main")
    lint_inventory = scan_wiki_pages("main", include_non_concepts=True)

    assert {page["slug"] for page in concepts} == {"valid"}
    assert {page["slug"] for page in lint_inventory} == {
        "valid", "plain", "missing-type", "empty-type"
    }


def test_catalog_does_not_read_external_symlinked_concepts(tmp_project, tmp_path):
    from services.wiki import scan_wiki_pages, wiki_path

    outside = tmp_path / "outside.md"
    outside.write_text(
        "---\ntype: Concept\ntitle: Secret external page\n---\nPrivate content\n",
        encoding="utf-8",
    )
    link = wiki_path("main") / "external.md"
    link.symlink_to(outside)

    assert "external" not in {page["slug"] for page in scan_wiki_pages("main")}
