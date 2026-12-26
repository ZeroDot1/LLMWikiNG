# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetch GitHub repository traffic metrics without blocking the event loop."""

import asyncio
import json
import os
import sys
import sysconfig
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx


def require_free_threaded_runtime() -> None:
    """Keep the maintenance workflow on the same Python runtime as the app."""
    if sys.version_info[:2] != (3, 15):
        raise RuntimeError(f"Traffic archive requires Python 3.15, got {sys.version.split()[0]}")
    if sysconfig.get_config_var("Py_GIL_DISABLED") != 1 or sys._is_gil_enabled():
        raise RuntimeError("Traffic archive requires free-threaded CPython with the GIL disabled")


def merge_time_series(history: list[dict[str, Any]], current_data: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge traffic records by UTC date while retaining chronological order."""
    lookup = {record["timestamp"][:10]: record for record in history}
    for record in current_data:
        lookup[record["timestamp"][:10]] = record
    return sorted(lookup.values(), key=lambda record: record["timestamp"])


def _read_json(path: Path) -> Any:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


async def _fetch(client: Any, url: str) -> Any:
    response = await client.get(url)
    response.raise_for_status()
    return response.json()


async def run_traffic_update(client: Any, base_url: str, output_dir: Path) -> None:
    """Fetch independent endpoints concurrently and offload local file I/O."""
    views, clones, referrers, paths = await asyncio.gather(
        _fetch(client, f"{base_url}/traffic/views"),
        _fetch(client, f"{base_url}/traffic/clones"),
        _fetch(client, f"{base_url}/traffic/popular/referrers"),
        _fetch(client, f"{base_url}/traffic/popular/paths"),
    )

    updates: list[tuple[Path, Any]] = []
    for name, response in (("views", views), ("clones", clones)):
        if name in response:
            target = output_dir / f"{name}.json"
            history = await asyncio.to_thread(_read_json, target)
            updates.append((target, merge_time_series(history, response[name])))
    if isinstance(referrers, list):
        updates.append((output_dir / "referrers.json", referrers))
    if isinstance(paths, list):
        updates.append((output_dir / "paths.json", paths))

    await asyncio.gather(*(asyncio.to_thread(_write_json, path, data) for path, data in updates))


async def main() -> None:
    require_free_threaded_runtime()
    repository = os.environ["REPO"]
    token = os.environ["TOKEN"]
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json",
    }
    async with httpx.AsyncClient(headers=headers, timeout=30) as client:
        await run_traffic_update(client, f"https://api.github.com/repos/{repository}", Path("traffic"))
    print(f"[OK] Traffic-Daten erfolgreich aktualisiert am {datetime.now(UTC).date().isoformat()}")


if __name__ == "__main__":
    asyncio.run(main())
