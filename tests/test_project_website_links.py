"""Verify that LLMWikiNG templates, CLI, and MCP link to the project website."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE_URL = "https://zerodot1.github.io/LLMWikiNG/"
TARGETS = [
    "templates/base.html",
    "templates/login.html",
    "templates/about.html",
    "templates/about_de.html",
    "templates/docs.html",
    "templates/docs_de.html",
    "templates/status.html",
    "wiki.sh",
    "start.sh",
    "backend/api/routes/mcp.py",
]


def test_project_website_links_present():
    for rel in TARGETS:
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert SITE_URL in text, f"Missing project website URL in {rel}"
