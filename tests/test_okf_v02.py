from datetime import datetime, UTC

from services.okf import assess_concept, validate_concept, validate_index, validate_log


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
