"""Tests for context-pack token estimation and German umlaut intent routing."""

from services.magma_retrieval import _ENTITY_PATTERN, _WHY_PATTERN, estimate_context_tokens


def test_estimate_context_tokens_empty_and_nonempty():
    assert estimate_context_tokens("") == 0
    assert estimate_context_tokens("hello world") >= 2
    assert estimate_context_tokens("a " * 1000) >= 1000


def test_german_umlaut_intent_patterns():
    assert _ENTITY_PATTERN.search("Welche Verknüpfung hat Entität X?") is not None
    assert _WHY_PATTERN.search("Was ist die Begründung dafür?") is not None
