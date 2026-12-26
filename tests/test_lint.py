# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für services.lint – Wiki-Gesundheitscheck."""

import pytest


class TestRunLint:
    """Tests für run_lint()."""

    def test_returns_all_keys(self, wiki_with_pages):
        from services.lint import run_lint
        result = run_lint("main")
        expected_keys = {"orphans", "missing", "stale", "missing_raw",
                         "missing_type", "broken_links", "no_tags",
                         "short_pages", "link_suggestions", "changed_sources",
                         "outdated_citations", "link_suggestions_truncated",
                         "okf_format_issues", "issue_count",
                         "components_count", "giant_component_size",
                         "giant_component_pct", "orphan_pct", "connectivity"}
        assert set(result.keys()) == expected_keys

    def test_summary_mode_reports_concept_count_without_changing_default_schema(self, wiki_with_pages):
        from services.lint import run_lint
        from services.wiki import get_all_wiki_pages

        assert "concept_count" not in run_lint("main")
        summary = run_lint("main", include_summary=True)
        assert summary["concept_count"] == len(get_all_wiki_pages("main"))

    def test_finds_missing_pages(self, wiki_with_pages):
        """index.md verlinkt 'nonexistent' – sollte als fehlend erkannt werden."""
        from services.lint import run_lint
        result = run_lint("main")
        missing_slugs = [m["slug"] for m in result["missing"]]
        assert "nonexistent" in missing_slugs

    def test_empty_wiki_no_issues(self, tmp_project):
        from services.lint import run_lint
        result = run_lint("main")
        assert result["issue_count"] == 0

    def test_reserved_files_follow_okf_v03_root_index_and_log_rules(self, tmp_project):
        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "index.md").write_text(
            '---\nokf_version: "0.3"\ntitle: Example bundle\ndescription: Wiki metadata.\nlicense: CC-BY-4.0\n---\n# Index\n', encoding="utf-8"
        )
        (wiki_root / "log.md").write_text(
            '---\nokf_version: "0.2"\n---\n# Log\n', encoding="utf-8"
        )
        from services.lint import run_lint
        result = run_lint("main")
        assert {item["slug"] for item in result["okf_format_issues"]} == {"log"}

    def test_nested_reserved_files_are_checked_at_their_bundle_scope(self, tmp_project):
        nested = tmp_project / "wikis" / "main" / "nested"
        nested.mkdir()
        (nested / "index.md").write_text(
            "---\ntitle: Nested index\n---\n# Nested\n", encoding="utf-8"
        )
        (nested / "log.md").write_text(
            "# Nested log\n\n## 2026-02-30\n* Invalid date.\n", encoding="utf-8"
        )

        from services.lint import run_lint
        result = run_lint("main")

        by_file = {item["file"]: item["errors"] for item in result["okf_format_issues"]}
        assert "nested/index.md" in by_file
        assert "index.md below the bundle root must not contain frontmatter" in by_file["nested/index.md"]
        assert "nested/log.md" in by_file
        assert "log date headings must use YYYY-MM-DD" in by_file["nested/log.md"]

    def test_missing_optional_tags_are_advisory(self, tmp_project):
        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "minimal.md").write_text(
            "---\ntype: Concept\n---\nA conformant minimal concept.", encoding="utf-8"
        )
        from services.lint import run_lint
        result = run_lint("main")
        assert result["issue_count"] == 0
        assert [page["slug"] for page in result["no_tags"]] == ["minimal"]

    def test_nonexistent_wiki(self, tmp_project):
        from services.lint import run_lint
        result = run_lint("nonexistent")
        assert result["issue_count"] == 0
        assert result["orphans"] == []

    def test_detects_missing_type(self, tmp_project):
        """Seiten ohne type-Feld im Frontmatter."""
        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "no-type.md").write_text(
            "# No Type\n\nInhalt ohne Frontmatter.",
            encoding="utf-8",
        )
        from services.lint import run_lint
        result = run_lint("main")
        slugs = [p["slug"] for p in result["missing_type"]]
        assert "no-type" in slugs

    def test_detects_broken_relative_markdown_link(self, tmp_project):
        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "source.md").write_text(
            "---\ntype: Concept\ntitle: Source\ntags: [test]\n---\n# Source\n[Missing](./missing.md)",
            encoding="utf-8",
        )
        from services.lint import run_lint
        result = run_lint("main")
        assert result["broken_links"] == [{"page_title": "Source", "page_slug": "source", "target": "./missing.md"}]

    def test_multiline_yaml_tags_recognized_and_advisory_not_blocking(self, tmp_project):
        """YAML-Listen-Tags werden erkannt; Orphans/Short-Pages blockieren issue_count nicht."""
        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "yaml-tags.md").write_text(
            "---\ntype: Concept\ntitle: YAML Tags\ntags:\n- llm\n- memory\n---\n# YAML Tags\n\nKurzer Text.",
            encoding="utf-8",
        )
        from services.lint import run_lint
        result = run_lint("main")
        assert result["no_tags"] == []
        assert result["missing_type"] == []
        assert result["issue_count"] == 0
        assert any(p["slug"] == "yaml-tags" for p in result["orphans"])
        assert any(p["slug"] == "yaml-tags" for p in result["short_pages"])

    def test_ignores_links_inside_code_blocks(self, tmp_project):
        """Links und Rohquellen in Codeblöcken werden nicht als defekte Links gemeldet."""
        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "code-doc.md").write_text(
            "---\ntype: Reference\ntitle: Code Doc\ntags:\n- docs\n---\n"
            "# Code Doc\n\n"
            "Beispiel: `[Beispiel](./nicht-vorhanden.md)` und `[[FakeSlug]]`.\n\n"
            "```markdown\n[InCode](./missing-in-code.md)\n[[CodeSlug]]\n**Quelle:** `missing-raw.txt`\n```\n",
            encoding="utf-8",
        )
        from services.lint import run_lint
        result = run_lint("main")
        assert result["broken_links"] == []
        assert result["missing"] == []
        assert result["missing_raw"] == []
        assert result["issue_count"] == 0

    def test_finds_per_wiki_raw_archive(self, tmp_project):
        """Archivierte Rohquellen unter raw/<wiki>/<datei> werden von lint erkannt."""
        wiki_root = tmp_project / "wikis" / "main"
        raw_wiki_dir = tmp_project / "raw" / "main"
        raw_wiki_dir.mkdir(parents=True, exist_ok=True)
        (raw_wiki_dir / "2026-12-04-note.md").write_text("# Note", encoding="utf-8")
        (wiki_root / "note.md").write_text(
            "---\ntype: Reference\ntitle: Note\ntags:\n- test\n---\n# Note\n\n> **Quelle:** `2026-12-04-note.md`\n",
            encoding="utf-8",
        )
        from services.lint import run_lint
        result = run_lint("main")
        assert result["missing_raw"] == []
        assert result["issue_count"] == 0

    def test_ignores_external_url_sources_in_raw_check(self, tmp_project):
        """Externe HTTP/HTTPS-Quellen in **Quelle:** werden nicht als fehlende raw-Datei gemeldet."""
        wiki_root = tmp_project / "wikis" / "main"
        (wiki_root / "web-src.md").write_text(
            "---\ntype: Reference\ntitle: Web Source\ntags:\n- web\n---\n# Web\n\n- **Quelle:** `https://modelcontextprotocol.io/llms.txt`\n",
            encoding="utf-8",
        )
        from services.lint import run_lint
        result = run_lint("main")
        assert result["missing_raw"] == []
        assert result["issue_count"] == 0
