from tools.migrate_to_okf import ensure_okf_frontmatter
import yaml


def test_migration_adds_only_required_type_and_preserves_extensions():
    result = ensure_okf_frontmatter("# Notes\n\n[[other-page]]\n", "notes.md")
    assert "type: Concept" in result
    assert "title:" not in result
    assert "timestamp:" not in result
    assert "[Other Page](/other-page.md)" in result


def test_migration_converts_created_and_source_to_okf_provenance():
    source = """---
created: 2026-12-01
source: notes/source.md
custom_field: keep me
---
# Notes
"""
    result = ensure_okf_frontmatter(source, "notes.md")
    assert "generated:" in result
    assert "by: process:llmwiking-okf-migration" in result
    metadata = yaml.safe_load(result.split("---", 2)[1])
    assert metadata["generated"]["at"] == "2026-12-01T00:00:00Z"
    assert "sources:" in result
    assert "resource: /references/notes/source.md" in result
    assert "custom_field: keep me" in result
    assert "created:" not in result
    assert "source: notes/source.md" not in result


def test_migration_leaves_reserved_files_untouched():
    content = "---\nokf_version: '0.1'\n---\n# Legacy index\n"
    assert ensure_okf_frontmatter(content, "index.md") == content


def test_migration_rejects_unclosed_frontmatter():
    try:
        ensure_okf_frontmatter("---\ntype: Concept\n", "broken.md")
    except ValueError as exc:
        assert "closing delimiter" in str(exc)
    else:
        raise AssertionError("unclosed frontmatter was silently accepted")
