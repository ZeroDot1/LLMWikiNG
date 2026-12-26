"""Unit tests for suggest_missing_wikilinks cross-linking helper."""

from services.lint import suggest_missing_wikilinks


def test_suggest_missing_wikilinks_filters_linked_code_and_self():
    known = {
        "magma": "MAGMA Graph",
        "okf": "Open Knowledge Format",
        "self-page": "Self Page",
    }
    content = (
        "This mentions MAGMA Graph and Self Page.\n"
        "Already linked [[okf|Open Knowledge Format]].\n"
        "```python\n# Open Knowledge Format in code\n```\n"
    )
    res = suggest_missing_wikilinks(content, known, current_slug="self-page")
    assert len(res) == 1
    assert res[0]["slug"] == "magma"
    assert res[0]["suggested_link"] == "[[magma|MAGMA Graph]]"
