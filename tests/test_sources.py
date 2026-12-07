# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later

from services.sources import (
    ensure_source_attribution,
    has_source_footer,
    list_pages_missing_sources,
    normalize_sources,
    read_source_metadata,
)


def test_source_footer_is_final_and_supports_multiple_sources():
    content = "---\ntype: Concept\ntitle: Sample\ntags: []\n---\n\n# Sample\n\nReadable body.\n"
    sources = [
        {"resource": "https://example.org/article", "title": "Article"},
        {"resource": "/raw/main/book.pdf", "title": "Book archive"},
    ]

    updated = ensure_source_attribution(content, sources)

    assert updated.rstrip().endswith("- [Book archive](/LLMWikiNG/raw/main/book.pdf)")
    assert updated.count("## Sources") == 1
    assert "- [Article](https://example.org/article)" in updated
    assert read_source_metadata(updated)[1] == normalize_sources(sources)
    assert has_source_footer(updated)


def test_source_footer_update_is_idempotent_and_replaces_old_footer():
    content = "---\ntype: Concept\ntitle: Sample\ntags: []\n---\n\n# Sample\n\nBody.\n"
    first = ensure_source_attribution(content, ["https://old.example"])
    second = ensure_source_attribution(first, ["https://new.example", "https://other.example"])

    assert ensure_source_attribution(second) == second
    assert second.count("## Sources") == 1
    assert "old.example" not in second
    assert "new.example" in second and "other.example" in second


def test_source_footer_escapes_untrusted_titles_and_link_destinations():
    content = "---\ntype: Concept\ntitle: Safe\n---\n\n# Safe\n\nBody.\n"

    updated = ensure_source_attribution(content, [{
        "title": "<img src=x onerror=alert(1)> [source]",
        "resource": "https://example.org/a(b)",
    }])

    footer = updated.split("## Sources", 1)[1]
    assert "<img" not in footer
    assert "&lt;img" in footer
    assert r"\[source\]" in footer
    assert "a%28b%29" in footer


def test_source_finder_scans_all_wikis_and_detects_both_failure_modes(tmp_project):
    import core.config as config

    (tmp_project / "data" / "wikis.json").write_text(
        '[{"slug":"main","name":"Main"},{"slug":"research","name":"Research"}]',
        encoding="utf-8",
    )
    research = tmp_project / "wikis" / "research"
    research.mkdir()
    main = tmp_project / "wikis" / "main"
    (main / "no-source.md").write_text("# No source\n\nBody.\n", encoding="utf-8")
    (main / "metadata-only.md").write_text(
        '---\ntype: Concept\ntitle: Metadata only\nsources:\n  - resource: https://example.org\n---\n\n# Page\n\nBody.\n',
        encoding="utf-8",
    )
    (research / "footer-only.md").write_text(
        "# Footer only\n\nBody.\n\n---\n\n## Sources\n\n- [Example](https://example.org)\n",
        encoding="utf-8",
    )
    (research / "complete.md").write_text(
        ensure_source_attribution("---\ntype: Concept\ntitle: Complete\n---\n\n# Complete\n", ["https://ok.example"]),
        encoding="utf-8",
    )

    result = list_pages_missing_sources("all", limit=10)

    assert result["total"] == 3
    assert {page["source_status"] for page in result["pages"]} == {
        "missing", "missing_footer", "missing_metadata",
    }
    assert {page["wiki"] for page in result["pages"]} == {"main", "research"}


def test_source_finder_paginates_bounded_results(tmp_project):
    root = tmp_project / "wikis" / "main"
    for number in range(4):
        (root / f"page-{number}.md").write_text(f"# Page {number}\n", encoding="utf-8")

    page = list_pages_missing_sources("main", limit=2, offset=1)

    assert page["total"] == 4
    assert page["limit"] == 2
    assert len(page["pages"]) == 2


def test_rest_page_creation_and_source_update_preserve_multiple_citations(
    wiki_with_pages, sample_api_keys,
):
    from fastapi.testclient import TestClient
    from main import create_app

    _, key_data = sample_api_keys
    client = TestClient(create_app(), raise_server_exceptions=False)
    headers = {"X-API-Key": key_data["raw_key"]}
    created = client.post(
        "/LLMWikiNG/api/v1/wikis/main/pages",
        headers=headers,
        json={
            "slug": "multi-source",
            "content": "# Multiple sources\n\nReadable body.",
            "sources": [
                {"resource": "https://one.example", "title": "First"},
                {"resource": "https://two.example", "title": "Second"},
            ],
        },
    )
    assert created.status_code == 200
    page = client.get("/LLMWikiNG/api/v1/wikis/main/pages/multi-source", headers=headers)
    assert page.status_code == 200
    assert len(page.json()["frontmatter"]["sources"]) == 2
    assert page.json()["content"].count("## Sources") == 1

    updated = client.patch(
        "/LLMWikiNG/api/v1/wikis/main/pages/multi-source/sources",
        headers=headers,
        json={"sources": ["https://three.example", "https://four.example"]},
    )
    assert updated.status_code == 200
    final = client.get("/LLMWikiNG/api/v1/wikis/main/pages/multi-source", headers=headers).json()
    assert len(final["frontmatter"]["sources"]) == 2
    assert "three.example" in final["content"] and "four.example" in final["content"]


def test_editor_exposes_source_field_and_global_audit_page(client, auth_cookie, wiki_with_pages):
    import json
    from core.config import DATA_DIR

    (DATA_DIR / "wikis.json").write_text(json.dumps([{"slug": "main", "name": "Main"}]), encoding="utf-8")
    client.cookies.update(auth_cookie)

    editor = client.get("/LLMWikiNG/edit?wiki=main&filename=python.md")
    audit = client.get("/LLMWikiNG/sources/missing?wiki=all")

    assert editor.status_code == 200
    assert 'name="sources"' in editor.text
    assert audit.status_code == 200
    assert "sources.heading" in audit.text or "Pages missing source attribution" in audit.text
    assert "python" in audit.text


def test_archived_nested_source_is_readable_and_path_traversal_is_rejected(
    client, auth_cookie, tmp_project,
):
    client.cookies.update(auth_cookie)
    archived = tmp_project / "raw" / "main" / "source.txt"
    archived.parent.mkdir(parents=True)
    archived.write_text("Archived original source", encoding="utf-8")

    response = client.get("/LLMWikiNG/raw/main/source.txt")
    traversal = client.get("/LLMWikiNG/raw/../secrets.txt")

    assert response.status_code == 200
    assert "Archived original source" in response.text
    assert traversal.status_code in (400, 404)

    source_list = client.get("/LLMWikiNG/raw")
    assert source_list.status_code == 200
    assert "main/source.txt" in source_list.text
