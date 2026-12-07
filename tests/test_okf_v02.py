from datetime import datetime, UTC

from services.okf import (
    assess_concept, load_okf_frontmatter, load_okf_yaml, preserve_existing_metadata,
    resolve_bundle_reference,
    validate_concept, validate_index, validate_log,
)


def test_okf_v02_accepts_provenance_trust_and_extensions():
    document = """---
type: Reference
sources:
  - id: article
    resource: https://example.com/article
generated:
  by: agent/example-1
  at: 2026-09-19T12:00:00Z
verified:
  by: human:reviewer
  at: 2026-09-19T13:00:00Z
status: stable
custom_extension: preserved
---
# Example
"""
    assert validate_concept(document) == []


def test_okf_v02_requires_runtime_for_attested_computation():
    document = "---\ntype: Attested Computation\n---\n# Computation\n"
    assert "requires runtime" in " ".join(validate_concept(document))


def test_okf_v02_accepts_minimal_concept():
    assert validate_concept("---\ntype: Concept\n---\nKnowledge") == []


def test_okf_v02_tolerates_unknown_concept_types_and_extension_fields():
    document = "---\ntype: Producer-Specific Asset\ncustom_field: {arbitrary: true}\n---\nKnowledge"
    assert validate_concept(document) == []


def test_okf_v02_accepts_usage_provenance_and_computation_contract():
    document = """---
type: Attested Computation
runtime: python
parameters:
  - name: count
    type: integer
    required: true
executor:
  resource: references/run.md
  receipt: [result]
attester:
  resource: references/check.py
sources:
  - id: source-a
    resource: https://example.com/data
    author: team:finance-fpa
    usage_count: 7
    last_modified: 2026-12-01T10:00:00Z
    usage_window: {from: 2026-12-01T00:00:00Z, to: 2026-12-05T00:00:00Z}
usage_window:
  from: 2026-12-01T00:00:00Z
  to: 2026-12-05T00:00:00Z
---
# Computation
"""
    assert validate_concept(document) == []


def test_okf_v02_rejects_malformed_optional_metadata():
    document = """---
type: Reference
sources:
  - resource: https://example.com
    usage_count: -1
usage_window: {from: 2026-12-05T00:00:00Z, to: 2026-12-01T00:00:00Z}
---
Knowledge
"""
    errors = " ".join(validate_concept(document))
    assert "usage_count" in errors
    assert "usage_window" in errors

    invalid_author = """---
type: Reference
sources:
  - resource: https://example.com
    author: 42
---
Knowledge
"""
    assert "sources[].author" in " ".join(validate_concept(invalid_author))


def test_okf_v02_rejects_timestamps_without_explicit_timezone():
    document = """---
type: Reference
generated: {by: agent/test, at: '2026-12-01T10:00:00'}
stale_after: '2026-12-02T00:00:00'
---
Knowledge
"""
    errors = " ".join(validate_concept(document))
    assert "generated requires" in errors
    assert "stale_after" in errors


def test_okf_v03_rejects_invalid_actor_and_tolerates_unknown_status():
    document = """---
type: Reference
generated: {by: 'an agent', at: 2026-12-01T10:00:00Z}
status: [stable]
---
Knowledge
"""
    errors = " ".join(validate_concept(document))
    assert "generated requires" in errors
    # v0.3 consumers preserve and tolerate status values they do not know.
    assert "status" not in errors


def test_okf_v03_accepts_date_only_timestamps_and_team_actor():
    document = """---
type: Reference
generated: {by: 'team:finance-fpa', at: 2026-12-01}
verified: {by: 'process:nightly', at: '2026-12-02'}
stale_after: 2026-12-31
sources:
  resource: https://example.com/source
  author: team:finance-fpa
  last_modified: 2026-12-01
usage_window: {from: 2026-12-01, to: 2026-12-02}
tags: okf
---
Knowledge
"""
    assert validate_concept(document) == []


def test_okf_v03_accepts_singleton_parameters_without_required_and_empty_fields():
    document = """---
type: Attested Computation
runtime: python
parameters: {name: limit, type: integer}
sources: {resource: https://example.com/source}
verified: {by: 'human:reviewer', at: '2026-12-02T12:00:00Z'}
tags: []
---
Knowledge
"""
    assert validate_concept(document) == []


def test_okf_v03_trust_uses_only_verifications_current_with_generated_content():
    document = """---
type: Reference
generated: {by: agent/editor, at: '2026-12-05T00:00:00Z'}
verified:
  - {by: 'human:old-reviewer', at: '2026-12-04T00:00:00Z'}
  - {by: 'process:nightly', at: '2026-12-05T00:00:00Z'}
status: deprecated
superseded_by: /new-reference.md
stale_after: '2026-12-06T00:00:00Z'
---
Knowledge
"""
    result = assess_concept(document, now=datetime(2026, 12, 6, tzinfo=UTC))
    assert result["trust_tier"] == "machine-confirmed"
    assert result["current_verifications"] == 1
    assert result["current"] is False
    assert result["status"] == "deprecated"
    assert result["superseded_by"] == "/new-reference.md"
    assert result["stale"] is True


def test_okf_v03_malformed_generated_metadata_does_not_make_old_verification_current():
    document = """---
type: Reference
generated: {by: agent/editor, at: not-a-timestamp}
verified: {by: 'human:reviewer', at: '2026-12-05T00:00:00Z'}
---
Knowledge
"""
    result = assess_concept(document, now=datetime(2026, 12, 6, tzinfo=UTC))
    assert result["trust_tier"] == "unverified"
    assert result["current_verifications"] == 0


def test_okf_v03_verification_is_current_when_generated_is_absent():
    document = """---
type: Reference
verified: {by: 'human:reviewer', at: '2026-12-05T00:00:00Z'}
---
Knowledge
"""
    assert assess_concept(document)["trust_tier"] == "human-reviewed"


def test_okf_v03_malformed_freshness_is_not_reported_fresh_and_unknown_status_survives():
    document = "---\ntype: Reference\nstatus: review-needed\nstale_after: someday\n---\nKnowledge"
    result = assess_concept(document, now=datetime(2026, 12, 6, tzinfo=UTC))
    assert result["status"] == "review-needed"
    assert result["current"] is False
    assert result["stale"] is True
    assert result["malformed_stale_after"] is True


def test_okf_v03_preserves_bundle_index_metadata_and_unknown_version():
    index = """---
okf_version: "0.3"
title: Example bundle
description: A portable knowledge bundle.
license: CC-BY-4.0
x-example-owner: docs-team
---
# Contents
"""
    assert validate_index(index) == []
    assert validate_index(index.replace('"0.3"', '"0.4"')) == []


def test_okf_v02_reserved_index_and_log_rules():
    assert validate_index("# Bundle\n") == []
    assert validate_index('---\nokf_version: "0.2"\n---\n# Bundle\n') == []
    assert validate_index('---\nokf_version: "0.1"\n---\n# Bundle\n') == []
    assert validate_index('---\ntitle: Nested\n---\n# Nested\n', is_bundle_root=False)

    valid_log = "# Updates\n\n## 2026-12-06\n* Updated.\n\n## 2026-12-05\n* Created.\n"
    assert validate_log(valid_log) == []
    assert validate_log('---\nokf_version: "0.2"\n---\n# Updates\n')
    assert validate_log("# Updates\n\n## 2026-02-30\n")
    assert validate_log("# Updates\n\n## 2026-12-05\n\n## 2026-12-06\n")


def test_okf_v03_yaml_core_schema_and_duplicate_keys():
    values = load_okf_yaml("""flag: on
legacy_yes: yes
leading_zero: 01
octal: 0o10
boolean: true
merge_marker: <<
time_like: 1:20
""")
    assert values == {
        "flag": "on", "legacy_yes": "yes", "leading_zero": "01",
        "octal": 8, "boolean": True, "merge_marker": "<<", "time_like": "1:20",
    }
    # YAML 1.2 Core has no implicit timestamp type. RFC 3339 values remain
    # strings, which OKF timestamp fields parse according to their semantics.
    assert load_okf_yaml("date: 2026-12-01\ntime: 2026-12-01T10:00:00Z\n") == {
        "date": "2026-12-01", "time": "2026-12-01T10:00:00Z",
    }
    # Explicit YAML-native date values remain consumable by OKF timestamp fields.
    explicit_date = load_okf_yaml("date: !!timestamp 2026-12-01\n")
    assert explicit_date["date"].isoformat() == "2026-12-01"
    try:
        load_okf_yaml("key: first\nkey: second\n")
    except Exception as exc:
        assert "duplicate key" in str(exc)
    else:
        raise AssertionError("duplicate mapping keys must be rejected")


def test_update_preserves_unknown_okf_extension_fields_recursively():
    previous = "---\ntype: Reference\nx-owner: platform\nsources:\n  - id: manual\n    resource: /references/manual.md\n    x-review-state: approved\n---\nOld body\n"
    updated = "---\ntype: Reference\ntitle: New title\nsources:\n  - id: manual\n    resource: /references/new-manual.md\n---\nNew body\n"

    result = preserve_existing_metadata(updated, previous)
    parsed = load_okf_frontmatter(result)

    assert parsed.metadata["title"] == "New title"
    assert parsed.metadata["x-owner"] == "platform"
    assert parsed.metadata["sources"][0]["resource"] == "/references/new-manual.md"
    assert parsed.metadata["sources"][0]["x-review-state"] == "approved"
    assert parsed.content == "New body\n"


def test_okf_frontmatter_requires_exact_delimiter_lines_and_yaml_mapping():
    post = load_okf_frontmatter("---\ntype: Concept\n---\nBody")
    assert post.metadata == {"type": "Concept"}
    assert post.content == "Body"
    for malformed in (
        "--- \ntype: Concept\n---\nBody",
        "---\ntype: Concept\n--- \nBody",
        "---\n- Concept\n---\nBody",
    ):
        try:
            load_okf_frontmatter(malformed)
        except Exception:
            continue
        raise AssertionError("invalid OKF frontmatter was accepted")


def test_okf_v03_resolves_relative_and_bundle_root_paths_with_legacy_fallback(tmp_path):
    root = tmp_path / "bundle"
    (root / "nested").mkdir(parents=True)
    (root / "nested" / "neighbor.md").write_text("---\ntype: Concept\n---\n", encoding="utf-8")
    (root / "legacy.md").write_text("---\ntype: Concept\n---\n", encoding="utf-8")
    (root / "index.md").write_text('---\nokf_version: "0.2"\n---\n# Bundle\n', encoding="utf-8")
    assert resolve_bundle_reference("neighbor.md", "nested/page.md", bundle_root=root) == "nested/neighbor.md"
    assert resolve_bundle_reference("/legacy.md", "nested/page.md", bundle_root=root) == "legacy.md"
    assert resolve_bundle_reference(
        "legacy.md", "nested/page.md", bundle_root=root, allow_legacy_fallback=True,
    ) == "legacy.md"
    (root / "index.md").write_text('---\nokf_version: "0.3"\n---\n# Bundle\n', encoding="utf-8")
    assert resolve_bundle_reference("legacy.md", "nested/page.md", bundle_root=root) == "nested/legacy.md"
    assert resolve_bundle_reference("../../outside.md", "nested/page.md", bundle_root=root) is None


def test_attested_computation_is_only_reported_as_contract_readiness(tmp_path):
    root = tmp_path / "bundle"
    root.mkdir()
    body = "# Details\n\n## Computation\n\n```sql\nselect 1\n```\n"
    document = "---\ntype: Attested Computation\nruntime: sql\nattester: {resource: /check.py}\n---\n" + body
    result = assess_concept(document, bundle_root=root, source_path="nested/query.md")
    assert result["attestation_readiness"] == "contract-complete"
    assert result["attestation_executed"] is False
    assert result["computation_method"] == "inline"
    missing = document.replace("## Computation\n\n```sql\nselect 1\n```", "## Computation\n\nNo code yet.")
    assert assess_concept(missing, bundle_root=root)["attestation_readiness"] == "incomplete"
