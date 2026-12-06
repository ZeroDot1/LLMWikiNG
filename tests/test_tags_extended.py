# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
import pytest
from pathlib import Path

from core.config import wiki_path
from services.tags import (
    normalize_tag,
    parse_tags_from_fm,
    extract_hashtags,
    extract_tags,
    auto_generate_tags_for_content,
    build_tag_index,
    get_all_tags_aggregated,
    get_pages_by_tag,
    TAGS_STORE_FILE,
)
from services.sync import sync_tags_for_wiki
from services.search import local_search
from services.cache import get_cache


def test_normalize_tag():
    assert normalize_tag("  #KI & Machine-Learning  ") == "ki-machine-learning"
    assert normalize_tag("Python 3") == "python-3"


def test_parse_tags_from_fm_yaml_list():
    fm = """
type: Concept
title: "Test Page"
tags:
  - ki
  - python
  - deep-learning
"""
    tags = parse_tags_from_fm(fm)
    assert "ki" in tags
    assert "python" in tags
    assert "deep-learning" in tags


def test_parse_tags_from_fm_inline_list():
    fm = """
type: Concept
tags: [artificial-intelligence, neural-networks]
"""
    tags = parse_tags_from_fm(fm)
    assert tags == ["artificial-intelligence", "neural-networks"]


def test_okf_v03_scalar_tag_remains_one_tag_even_with_commas():
    assert parse_tags_from_fm('type: Concept\ntags: "research, ai"') == ["research-ai"]


def test_extract_hashtags():
    content = """---
tags: [main-tag]
---
# Page Title

Here is some text with inline hashtags like #python and #webdev.
```python
# this is code comment, not hashtag
```
`#not_a_tag`
"""
    hashtags = extract_hashtags(content)
    assert "python" in hashtags
    assert "webdev" in hashtags
    assert "this" not in hashtags


def test_auto_generate_tags():
    content = "Das ist ein Artikel über Künstliche Intelligenz, Machine Learning und neuronale Netze."
    tags = auto_generate_tags_for_content(content, title="KI Übersicht")
    assert len(tags) > 0


def test_auto_generate_tags_does_not_recurse_through_tag_cloud(monkeypatch):
    import services.tags as tag_service

    def unexpected_tag_cloud(*args, **kwargs):
        raise AssertionError("tag generation must not rebuild the tag cloud")

    monkeypatch.setattr(tag_service, "get_tag_cloud", unexpected_tag_cloud)
    tags = auto_generate_tags_for_content(
        "这是一个有关数据库索引和搜索性能的详细说明。",
        title="数据库索引",
    )
    assert tags
    assert all(normalize_tag(tag) == tag for tag in tags)


def test_auto_generate_uses_preloaded_tags_without_reopening_store(monkeypatch):
    import services.tags as tag_service

    monkeypatch.setattr(
        tag_service,
        "_load_tag_store",
        lambda: (_ for _ in ()).throw(AssertionError("store read in hot loop")),
    )
    tags = auto_generate_tags_for_content(
        "database search and index performance",
        title="Search",
        existing_tags={"database"},
    )
    assert "database" in tags


def test_sync_tags_backfills_empty_frontmatter(tmp_project, monkeypatch):
    import core.config as config
    import services.tags as tag_service

    monkeypatch.setattr(tag_service, "TAGS_STORE_FILE", config.DATA_DIR / "tags.json")
    page = wiki_path("main") / "tag-backfill-regression.md"
    page.write_text(
        "---\ntype: Concept\ntitle: Database Search\ntags: []\n---\n"
        "Database indexes improve full text search performance.\n",
        encoding="utf-8",
    )

    updated = sync_tags_for_wiki("main")

    assert updated == 1
    saved = page.read_text(encoding="utf-8")
    assert extract_tags(saved)
    assert "tags: []" not in saved


def test_tag_index_and_json_persistence():
    wiki_dir = wiki_path("test_tags_wiki")

    page1 = wiki_dir / "page1.md"
    page1.write_text("""---
type: Concept
title: "Seite Eins"
tags: [alpha, beta]
---
Inhalt Eins #inline_tag
""", encoding="utf-8")

    get_cache().clear()
    index = build_tag_index("test_tags_wiki", force_rebuild=True)
    assert "alpha" in index
    assert "beta" in index
    assert "inline-tag" in index

    # Verify data/tags.json file creation
    assert TAGS_STORE_FILE.exists()

    # Cleanup
    import shutil
    shutil.rmtree(wiki_dir, ignore_errors=True)


def test_force_tag_index_reads_each_page_only_once(monkeypatch):
    wiki_dir = wiki_path("single_read_tags")
    page = wiki_dir / "page.md"
    page.write_text(
        "---\ntype: Concept\ntitle: Search\ntags: [search, index]\n---\n# Search\n",
        encoding="utf-8",
    )
    original_read_text = Path.read_text
    reads = 0

    def counted_read_text(path, *args, **kwargs):
        nonlocal reads
        if path == page:
            reads += 1
        return original_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counted_read_text)
    get_cache().clear()
    index = build_tag_index("single_read_tags", force_rebuild=True)

    assert set(index) >= {"search", "index"}
    assert reads == 1


def test_aggregated_tag_statistics_include_coverage_and_assignments():
    wiki_dir = wiki_path("tag_stats_wiki")
    (wiki_dir / "first.md").write_text(
        "---\ntype: Concept\ntitle: First\ntags: [alpha, beta]\n---\n# First\n",
        encoding="utf-8",
    )
    (wiki_dir / "second.md").write_text(
        "---\ntype: Concept\ntitle: Second\ntags: [alpha]\n---\n# Second\n",
        encoding="utf-8",
    )
    get_cache().clear()

    stats = get_all_tags_aggregated("tag_stats_wiki")

    assert stats["total_tags"] == 2
    assert stats["tagged_pages"] == 2
    assert stats["page_count"] == 2
    assert stats["coverage"] == 100.0
    assert stats["tag_assignments"] == 3
    assert stats["average_tags_per_page"] == 1.5
    assert stats["most_used_tag"] == {"tag": "alpha", "count": 2}


def test_tag_search():
    res = local_search("tag:alpha", wiki="all")
    assert "results" in res
