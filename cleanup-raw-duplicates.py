#!/usr/bin/env python3
# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Find date-prefixed raw-file duplicates; deletion requires an explicit --apply."""

import argparse
import asyncio
import os
import re
import sys
import sysconfig

import httpx

DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}-")


def find_duplicates(raw_files: list[str]) -> dict[str, list[str]]:
    """Group date-prefixed variants by base name, retaining the original."""
    groups: dict[str, list[str]] = {}
    for filename in raw_files:
        basename = filename.rsplit("/", 1)[-1]
        short = basename
        while DATE_PREFIX.match(short):
            short = DATE_PREFIX.sub("", short, count=1)
        groups.setdefault(short, []).append(filename)
    return {
        short: [filename for filename in files if DATE_PREFIX.match(filename.rsplit("/", 1)[-1])]
        for short, files in sorted(groups.items())
        if any(DATE_PREFIX.match(filename.rsplit("/", 1)[-1]) for filename in files)
    }


async def run(*, apply: bool) -> int:
    if (
        sys.version_info[:2] != (3, 15)
        or sysconfig.get_config_var("Py_GIL_DISABLED") != 1
        or sys._is_gil_enabled()
    ):
        raise RuntimeError("Raw cleanup requires CPython 3.15 Free-Threaded with the GIL disabled")
    base_url = os.environ.get("LLMWIKI_API_BASE_URL", "").rstrip("/")
    api_key = os.environ.get("LLMWIKI_API_KEY", "")
    if not base_url or not api_key:
        print("Set LLMWIKI_API_BASE_URL and LLMWIKI_API_KEY in the environment.", file=sys.stderr)
        return 2

    headers = {"X-API-Key": api_key, "Accept": "application/json"}
    async with httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(30.0)) as client:
        response = await client.get(f"{base_url}/raw")
        response.raise_for_status()
        raw_files = response.json().get("raw_files", [])
        duplicates = find_duplicates(raw_files)
        all_dupes = [filename for files in duplicates.values() for filename in files]

        print(f"Raw-Dateien: {len(raw_files)}; Gruppen mit Datumspräfix-Duplikaten: {len(duplicates)}")
        for short, files in duplicates.items():
            print(f"  {short}: {len(files)} Duplikat(e)")
        print(f"Zur Löschung markiert: {len(all_dupes)}")
        if not all_dupes or not apply:
            print("Nur Vorschau. Zum Löschen --apply angeben." if all_dupes else "Keine Duplikate gefunden.")
            return 0

        result_response = await client.post(f"{base_url}/raw/delete", json={"filenames": all_dupes})
        result_response.raise_for_status()
        result = result_response.json()
        print(f"Gelöscht: {len(result.get('deleted', []))}; Fehler: {len(result.get('errors', []))}")
        for error in result.get("errors", [])[:10]:
            print(f"  {error}")
        remaining_response = await client.get(f"{base_url}/raw")
        remaining_response.raise_for_status()
        print(f"Verbleibende Raw-Dateien: {len(remaining_response.json().get('raw_files', []))}")
        return 1 if result.get("errors") else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="delete listed duplicates (default is preview only)")
    args = parser.parse_args()
    try:
        return asyncio.run(run(apply=args.apply))
    except httpx.HTTPError as exc:
        print(f"API request failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
