"""Unit tests for MCP matrix search snippet cleaning and ingest title derivation."""

from api.routes.mcp import _clean_matrix_snippet, _derive_ingest_title


def test_clean_matrix_snippet_strips_mark_tags():
    raw = "...<mark>MAGMA</mark>  is\n\ta <mark>graph</mark>..."
    assert _clean_matrix_snippet(raw) == "...MAGMA is a graph..."
    assert _clean_matrix_snippet("") == ""


def test_derive_ingest_title_from_heading_or_doc_id():
    assert _derive_ingest_title("Explicit", "# Heading", "my-doc") == "Explicit"
    assert _derive_ingest_title("", "# My Heading\nBody", "my-doc") == "My Heading"
    assert _derive_ingest_title("", "No heading here", "my-cool_doc") == "My Cool Doc"
