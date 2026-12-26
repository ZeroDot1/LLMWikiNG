"""Unit tests for OKF v0.3 compliance inspection helper."""

from services.okf import summarize_okf_compliance


def test_summarize_okf_compliance_with_extensions():
    meta = {
        "okf": "0.3",
        "type": "concept",
        "title": "MAGMA",
        "sources": [{"url": "https://example.org"}],
        "x_custom_producer": "agent-v2",
    }
    res = summarize_okf_compliance(meta)
    assert res["compliant"] is True
    assert res["okf_version"] == "0.3"
    assert res["has_type"] is True
    assert res["has_sources"] is True
    assert res["extension_keys"] == ["x_custom_producer"]


def test_summarize_okf_compliance_missing_type():
    res = summarize_okf_compliance({"okf": "0.3", "title": "NoType"})
    assert res["compliant"] is False
    assert res["has_type"] is False
