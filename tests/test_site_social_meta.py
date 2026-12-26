"""Tests for static site OpenGraph/Twitter social meta tags and i18n JSON integrity."""

import json
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent.parent / "site"
HTML_PAGES = ["index.html", "features.html", "interfaces.html", "changelog.html"]


def test_site_pages_have_social_meta_tags():
    for page in HTML_PAGES:
        html = (SITE_DIR / page).read_text(encoding="utf-8")
        assert 'property="og:image"' in html, f"{page} missing og:image"
        assert 'property="og:image:type"' in html, f"{page} missing og:image:type"
        assert 'name="twitter:card"' in html, f"{page} missing twitter:card"
        assert 'name="twitter:image"' in html, f"{page} missing twitter:image"
        assert 'rel="canonical"' in html, f"{page} missing canonical link"


def test_site_social_images_exist():
    for img in ("og-en-wide.png", "og-en-square.png"):
        path = SITE_DIR / img
        assert path.is_file(), f"Missing social image: {img}"
        assert path.stat().st_size > 1024, f"Social image too small: {img}"


def test_site_i18n_json_valid():
    data = json.loads((SITE_DIR / "data" / "i18n.json").read_text(encoding="utf-8"))
    assert "en" in data and "de" in data
    assert len(data["en"]) > 10
    assert len(data["de"]) > 10
