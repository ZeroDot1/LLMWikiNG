"""Automated DE/EN translation key parity tests for site/ and lang/."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _flat_keys(obj: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for k, v in obj.items():
        full = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            keys |= _flat_keys(v, full)
        else:
            keys.add(full)
    return keys


def test_site_i18n_parity_and_html_keys():
    data = json.loads((ROOT / "site" / "data" / "i18n.json").read_text(encoding="utf-8"))
    de_keys = set(data["de"].keys())
    en_keys = set(data["en"].keys())
    assert de_keys == en_keys, f"DE/EN mismatch: {de_keys ^ en_keys}"

    for page in ("index.html", "features.html", "interfaces.html", "changelog.html"):
        html = (ROOT / "site" / page).read_text(encoding="utf-8")
        for attr in ("data-i18n", "data-i18n-placeholder"):
            for key in re.findall(rf'{attr}="([^"]+)"', html):
                assert key in de_keys and key in en_keys, f"{page}: missing {attr} key '{key}'"


def test_app_lang_json_parity():
    de = json.loads((ROOT / "lang" / "de.json").read_text(encoding="utf-8"))
    en = json.loads((ROOT / "lang" / "en.json").read_text(encoding="utf-8"))
    assert _flat_keys(de) == _flat_keys(en)
