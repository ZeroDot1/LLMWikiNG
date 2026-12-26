"""Tests ensuring zero external font CDNs are used across site/, templates/, static/, and backend/."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_FONT_HOSTS = (
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "use.typekit.net",
    "fonts.bunny.net",
    "cdn.jsdelivr.net/npm/@fontsource",
)


def test_no_external_font_urls_in_project():
    for folder in ("site", "templates", "static", "backend"):
        base = ROOT / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".html", ".css", ".js", ".py"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for host in FORBIDDEN_FONT_HOSTS:
                assert host not in text, f"External font host {host} found in {path.relative_to(ROOT)}"


def test_site_html_enforces_font_src_self_csp():
    site_dir = ROOT / "site"
    for page in ("index.html", "features.html", "interfaces.html", "changelog.html"):
        html = (site_dir / page).read_text(encoding="utf-8")
        assert "font-src 'self'" in html, f"{page} missing font-src 'self' in CSP"
