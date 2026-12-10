# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later

import pytest
import sys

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


def test_source_footer_shows_recorded_last_modified_date():
    content = "---\ntype: Reference\ntitle: Dated source\n---\n\n# Dated source\n"

    updated = ensure_source_attribution(content, [{
        "id": "dated-source",
        "title": "Dated source",
        "resource": "https://example.org/policy",
        "last_modified": "2026-12-01T10:00:00Z",
    }])

    assert "Last modified: `2026-12-01T10:00:00Z`" in updated


def test_newer_recorded_source_version_flags_only_the_older_citation(tmp_project):
    from services.cache import invalidate_wiki_cache
    from services.source_freshness import find_outdated_sources, latest_source_versions

    root = tmp_project / "wikis" / "main"
    resource = "https://example.org/policy"

    def write_revision(slug: str, days: int, last_modified: str) -> str:
        content = ensure_source_attribution(
            f"---\ntype: Reference\ntitle: Policy revision {days}\n---\n\n"
            f"# Policy revision {days}\n\nThe answer is {days} days.\n",
            [{
                "id": "policy",
                "title": "Retention policy",
                "resource": resource,
                "last_modified": last_modified,
            }],
        )
        (root / f"{slug}.md").write_text(content, encoding="utf-8")
        return content

    old_content = write_revision("policy-v1", 17, "2026-11-30T10:00:00Z")
    new_content = write_revision("policy-v2", 42, "2026-12-08T10:00:00Z")
    invalidate_wiki_cache("main")
    version_index = latest_source_versions("main")

    old_result = find_outdated_sources("main", "policy-v1", old_content, version_index=version_index)
    new_result = find_outdated_sources("main", "policy-v2", new_content, version_index=version_index)

    assert len(old_result) == 1
    assert old_result[0]["cited_last_modified"] == "2026-11-30T10:00:00Z"
    assert old_result[0]["latest_last_modified"] == "2026-12-08T10:00:00Z"
    assert old_result[0]["latest_page_slug"] == "policy-v2"
    assert new_result == []

    newer_content = write_revision("policy-v3", 42, "2026-12-09T08:00:00Z")
    invalidate_wiki_cache("main")
    refreshed = latest_source_versions("main")
    assert find_outdated_sources("main", "policy-v2", new_content, version_index=refreshed)[0]["latest_last_modified"] == "2026-12-09T08:00:00Z"
    assert find_outdated_sources("main", "policy-v3", newer_content, version_index=refreshed) == []


def test_ui_assessment_and_lint_show_source_dates_and_older_citation_warning(tmp_project):
    from services.cache import invalidate_wiki_cache
    from services.okf import assess_concept
    from services.lint import run_lint

    root = tmp_project / "wikis" / "main"
    shared = "https://example.org/policy"
    old = ensure_source_attribution(
        "---\ntype: Reference\ntitle: Policy revision one\n---\n\n# Policy\n\n17 days.\n",
        [{"id": "policy", "resource": shared, "title": "Policy manual", "last_modified": "2026-11-30T10:00:00Z"}],
    )
    new = ensure_source_attribution(
        "---\ntype: Reference\ntitle: Policy revision two\n---\n\n# Policy\n\n42 days.\n",
        [{"id": "policy", "resource": shared, "title": "Policy manual", "last_modified": "2026-12-08T10:00:00Z"}],
    )
    (root / "policy-v1.md").write_text(old, encoding="utf-8")
    (root / "policy-v2.md").write_text(new, encoding="utf-8")
    invalidate_wiki_cache("main")

    assessment = assess_concept(old, bundle_root=root, wiki="main", source_path="policy-v1.md")
    newest_assessment = assess_concept(new, bundle_root=root, wiki="main", source_path="policy-v2.md")
    lint = run_lint("main")

    assert assessment["source_dates"][0]["last_modified"] == "2026-11-30T10:00:00Z"
    assert assessment["outdated_sources"][0]["latest_last_modified"] == "2026-12-08T10:00:00Z"
    assert newest_assessment["outdated_sources"] == []
    assert lint["outdated_citations"][0]["page_slug"] == "policy-v1"
    assert lint["outdated_citations"][0]["cited_last_modified"] == "2026-11-30T10:00:00Z"


def test_page_template_renders_source_date_and_advisory(tmp_project):
    from jinja2 import Environment

    snippet = Environment().from_string(
        "{% if assessment.outdated_sources %}"
        "{{ _('page.okf_source_may_be_outdated') }} "
        "{{ assessment.outdated_sources[0].cited_last_modified }} "
        "{{ assessment.outdated_sources[0].latest_last_modified }}"
        "{% endif %}"
    )
    output = snippet.render(
        assessment={"outdated_sources": [{
            "cited_last_modified": "2026-11-30T10:00:00Z",
            "latest_last_modified": "2026-12-08T10:00:00Z",
        }]},
        _=lambda key: "A newer source revision is recorded" if key == "page.okf_source_may_be_outdated" else key,
    )
    assert "A newer source revision is recorded" in output
    assert "2026-11-30T10:00:00Z" in output
    assert "2026-12-08T10:00:00Z" in output


def test_html_extraction_keeps_article_and_skips_chrome(tmp_path):
    from services.sources import extract_source_text

    page = tmp_path / "article.html"
    page.write_text(
        "<html><nav>Menu</nav><main><h1>Article</h1><p>Readable <b>story</b>.</p>"
        "<script>secret()</script></main></html>", encoding="utf-8",
    )
    text = extract_source_text(page)
    assert "Article" in text and "Readable story." in text
    assert "Menu" not in text and "secret" not in text


def test_web_ingest_source_metadata_cites_url_redirect_and_archive():
    import json
    from services.sources import build_ingest_sources_json

    sources = json.loads(build_ingest_sources_json(
        "https://example.org/start", "https://example.org/final", "Article", "/raw/main/article.html",
    ))
    assert [source["resource"] for source in sources] == [
        "https://example.org/start", "https://example.org/final", "/raw/main/article.html",
    ]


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

    full_audit = list_pages_missing_sources("all", limit=10, include_complete=True)
    assert full_audit["total"] == 4
    assert full_audit["scanned_total"] == 4
    assert full_audit["status_counts"] == {
        "missing": 1, "missing_footer": 1, "missing_metadata": 1, "complete": 1,
    }
    complete = next(page for page in full_audit["pages"] if page["slug"] == "complete")
    assert complete["source_status"] == "complete"
    assert complete["sources"][0]["resource"] == "https://ok.example"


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


def test_source_audit_api_can_list_complete_and_incomplete_pages(sample_api_keys, tmp_project):
    from fastapi.testclient import TestClient
    from main import create_app

    _, key_data = sample_api_keys
    root = tmp_project / "wikis" / "main"
    (root / "with-sources.md").write_text(
        ensure_source_attribution("---\ntype: Concept\ntitle: Cited\n---\n\n# Cited\n", ["https://example.org/ref"]),
        encoding="utf-8",
    )
    (root / "without-sources.md").write_text("# Uncited\n\nBody.\n", encoding="utf-8")
    client = TestClient(create_app(), raise_server_exceptions=False)
    response = client.get(
        "/LLMWikiNG/api/v1/sources/missing?wiki=main&include_complete=true",
        headers={"X-API-Key": key_data["raw_key"]},
    )

    assert response.status_code == 200
    report = response.json()
    assert report["include_complete"] is True
    assert report["scanned_total"] >= 2
    assert report["status_counts"]["complete"] >= 1
    assert {page["source_status"] for page in report["pages"]} >= {"complete", "missing"}


def test_source_review_flags_and_resolves_only_after_evidence_backed_edit(
    sample_api_keys, tmp_project, monkeypatch,
):
    from fastapi.testclient import TestClient
    from main import create_app
    from services.source_reviews import flag_source_review, list_source_reviews, resolve_source_review

    root = tmp_project / "wikis" / "main"
    page_path = root / "reviewable.md"
    page_path.write_text(
        ensure_source_attribution(
            "---\ntype: Concept\ntitle: Reviewable\nsources:\n  - id: source-a\n    resource: https://example.org/a\n    title: Primary source\n---\n\n# Reviewable\n\nOriginal claim.\n",
            [{"id": "source-a", "resource": "https://example.org/a", "title": "Primary source"}],
        ),
        encoding="utf-8",
    )

    finding, created = flag_source_review(
        "main", "reviewable", claim="Original claim.", reason="The cited text appears to differ.",
        source_ids=["source-a"], flagged_by="test-agent",
    )
    assert created is True
    duplicate, created_again = flag_source_review(
        "main", "reviewable", claim="Original claim.", reason="Duplicate report.",
        source_ids=["source-a"], flagged_by="test-agent",
    )
    assert created_again is False
    assert duplicate["id"] == finding["id"]

    with pytest.raises(ValueError, match="Update the page"):
        resolve_source_review(
            "main", "reviewable", finding["id"], resolution="Corrected from source.",
            resolved_by="test-agent", source_ids=["source-a"],
        )
    page_path.write_text(page_path.read_text(encoding="utf-8").replace("Original claim.", "Qualified claim."), encoding="utf-8")
    with pytest.raises(ValueError, match="At least one recorded source ID"):
        resolve_source_review(
            "main", "reviewable", finding["id"], resolution="Qualified from source.",
            resolved_by="test-agent", source_ids=[],
        )
    resolved = resolve_source_review(
        "main", "reviewable", finding["id"], resolution="Qualified from source text.",
        resolved_by="test-agent", resolution_type="qualified", source_ids=["source-a"],
    )
    assert resolved["status"] == "resolved"
    assert resolved["resolution_source_ids"] == ["source-a"]
    assert list_source_reviews("main", status="resolved")["total"] == 1


def test_parallel_source_review_flags_do_not_overwrite_each_other(tmp_project):
    from concurrent.futures import ThreadPoolExecutor
    from services.source_reviews import flag_source_review

    page_path = tmp_project / "wikis" / "main" / "parallel-review.md"
    page_path.write_text(
        ensure_source_attribution(
            "---\ntype: Concept\ntitle: Parallel\n---\n\n# Parallel\n\nClaim.\n",
            ["https://example.org/source"],
        ),
        encoding="utf-8",
    )

    def flag(number):
        return flag_source_review(
            "main", "parallel-review", claim=f"Claim {number}",
            reason="Concurrent finding", source_ids=["https://example.org/source"],
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(flag, range(8)))

    from services.okf import load_okf_frontmatter
    saved = load_okf_frontmatter(page_path.read_text(encoding="utf-8"))
    assert len(saved.metadata["source_reviews"]) == 8
    assert sum(created for _entry, created in results) == 8


def test_source_review_rest_and_webui_routes_render_and_record(tmp_project, sample_api_keys, client, auth_cookie):
    import json
    from fastapi.testclient import TestClient
    from main import create_app

    (tmp_project / "data" / "wikis.json").write_text(
        json.dumps([{"slug": "main", "name": "Main"}]), encoding="utf-8",
    )
    _, key_data = sample_api_keys
    from core.storage import create_key
    _, read_only_raw = create_key(key_data["admin"]["id"], "Read-only review test", scopes=["read"])
    page_path = tmp_project / "wikis" / "main" / "review-route.md"
    page_path.write_text(
        ensure_source_attribution(
            "---\ntype: Concept\ntitle: Route review\nsources:\n  - id: source-route\n    resource: https://example.org/route\n---\n\n# Route review\n\nRoute claim.\n",
            [{"id": "source-route", "resource": "https://example.org/route"}],
        ), encoding="utf-8",
    )
    api_client = TestClient(create_app(), raise_server_exceptions=False)
    headers = {"X-API-Key": key_data["raw_key"]}
    queued = api_client.get("/LLMWikiNG/api/v1/sources/reviews?wiki=all", headers=headers)
    assert queued.status_code == 200
    assert queued.json()["total"] == 0
    denied = api_client.post(
        "/LLMWikiNG/api/v1/wikis/main/pages/review-route/source-reviews",
        headers={"X-API-Key": read_only_raw},
        json={"claim": "Route claim.", "reason": "Check wording", "source_ids": ["source-route"]},
    )
    assert denied.status_code == 403
    flagged = api_client.post(
        "/LLMWikiNG/api/v1/wikis/main/pages/review-route/source-reviews",
        headers=headers,
        json={"claim": "Route claim.", "reason": "Check wording", "source_ids": ["source-route"]},
    )
    assert flagged.status_code == 200
    finding = flagged.json()["review"]
    assert finding["status"] == "needs_human_review"

    client.cookies.update(auth_cookie)
    page = client.get("/LLMWikiNG/sources/review")
    assert page.status_code == 200
    assert "Route claim." in page.text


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

    full_audit = client.get("/LLMWikiNG/sources/missing?wiki=all&all_pages=1")
    assert full_audit.status_code == 200
    assert 'name="all_pages"' in full_audit.text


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


def test_cli_ingest_creates_human_readable_page_with_final_source_and_fallback_summary(
    tmp_project,
):
    import frontmatter
    import os
    import shutil
    import subprocess
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    shutil.copytree(repo / "backend", tmp_project / "backend", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(repo / "scripts", tmp_project / "scripts", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(repo / "wiki.sh", tmp_project / "wiki.sh")
    source = tmp_project / "source article.txt"
    source.write_text(
        "A reliable sample article. It preserves the first source fact.\n\n"
        "A second paragraph contains another factual detail.\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env.update({
        "PROJECT_ROOT": str(tmp_project),
        "WIKI_DIR": str(tmp_project / "wikis" / "main"),
        "WIKIS_ROOT": str(tmp_project / "wikis"),
        "RAW_DIR": str(tmp_project / "raw"),
        "EXPORT_DIR": str(tmp_project / "output_docs"),
        "LLM_BACKEND": "none",
        "LLMWIKI_BASE_PATH": "/LLMWikiNG",
        "LLMWIKI_PYTHON": sys.executable,
    })

    result = subprocess.run(
        ["bash", str(tmp_project / "wiki.sh"), "ingest", str(source)],
        cwd=tmp_project, env=env, text=True, capture_output=True, timeout=90,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    pages = [p for p in (tmp_project / "wikis" / "main").glob("*.md") if p.name not in {"index.md", "log.md"}]
    assert len(pages) == 1
    page_path = pages[0]
    post = frontmatter.load(page_path)
    raw_resource = post["sources"][0]["resource"]
    archived = tmp_project / raw_resource.lstrip("/")
    assert archived.is_file()
    content = page_path.read_text(encoding="utf-8")
    assert content.index("## Sources") > content.index("## Querverweise")
    expected_source_url = "/LLMWikiNG" + raw_resource.replace(" ", "%20")
    assert content.rstrip().endswith(f"- [source article.txt]({expected_source_url})")
    assert "A reliable sample article." in content
    assert "Keine Zusammenfassung erstellt" not in content
    assert post["timestamp"] and post["ingested_at"] and post["description"]
    assert post["tags"]
    assert {"sample", "article"}.issubset(set(post["tags"]))
    assert post["description"].startswith("A reliable sample article.")


def test_cli_ingest_uses_readable_fallback_when_agent_backend_has_no_local_summarizer(tmp_path):
    import frontmatter
    import os
    import shutil
    import subprocess
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    shutil.copytree(repo / "backend", tmp_path / "backend", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(repo / "scripts", tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(repo / "wiki.sh", tmp_path / "wiki.sh")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_agent = fake_bin / "agy"
    fake_agent.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_agent.chmod(0o755)
    source = tmp_path / "agent-source.txt"
    (tmp_path / "wikis" / "main").mkdir(parents=True)
    source.write_text(
        "A verified local source contains the first fact. The second sentence preserves its context.\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env.update({
        "PROJECT_ROOT": str(tmp_path),
        "WIKI_DIR": str(tmp_path / "wikis" / "main"),
        "WIKIS_ROOT": str(tmp_path / "wikis"),
        "RAW_DIR": str(tmp_path / "raw"),
        "EXPORT_DIR": str(tmp_path / "output_docs"),
        "LLM_BACKEND": "agy",
        "LLMWIKI_PYTHON": sys.executable,
        "PATH": f"{fake_bin}:{env['PATH']}",
    })

    result = subprocess.run(
        ["bash", str(tmp_path / "wiki.sh"), "ingest", str(source)],
        cwd=tmp_path, env=env, text=True, capture_output=True, timeout=90,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    page = next(path for path in (tmp_path / "wikis" / "main").glob("*.md") if path.name not in {"index.md", "log.md"})
    post = frontmatter.load(page)
    assert "A verified local source contains the first fact." in post.content
    assert post["tags"]
    assert not {"the", "from", "with", "this"}.intersection(post["tags"])
    assert post["description"].startswith("A verified local source contains the first fact.")
    assert "## Sources" in post.content


def test_ingest_context_webui_returns_related_pages_and_agent_prompt(
    client, auth_cookie, tmp_project, monkeypatch,
):
    import json
    import re
    (tmp_project / "data" / "wikis.json").write_text(
        json.dumps([{"slug": "main", "name": "Main"}]), encoding="utf-8",
    )
    page_path = tmp_project / "wikis" / "main" / "new-source.md"
    page_path.write_text(
        "---\ntype: Concept\ntitle: New source\n---\n# New source\n\nMatrix index example.\n",
        encoding="utf-8",
    )
    client.cookies.update(auth_cookie)
    ingest_page = client.get("/LLMWikiNG/ingest?wiki=main")
    token = re.search(r'<meta name="csrf-token" content="([^"]+)"', ingest_page.text).group(1)

    async def fake_pack(wiki, query, **kwargs):
        return {
            "wiki": wiki, "query": query, "used_tokens": 30, "max_tokens": 2400,
            "pages": [{"wiki": "main", "slug": "matrix-guide", "title": "Matrix guide"}],
            "context_markdown": "bounded source context",
        }

    monkeypatch.setattr("services.magma_retrieval.pack_context_for_query", fake_pack)
    response = client.post(
        "/LLMWikiNG/ingest/context",
        headers={"X-CSRF-Token": token},
        json={"wiki": "main", "slugs": ["new-source"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pages"][0]["slug"] == "matrix-guide"
    assert "new-source" in body["related_prompt"]
    assert "bounded source context" in body["related_prompt"]
