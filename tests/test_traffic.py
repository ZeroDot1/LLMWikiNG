# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the asynchronous GitHub traffic archive helper."""

import json
from pathlib import Path

import pytest

from scripts.update_traffic import merge_time_series, run_traffic_update


def test_merge_time_series_replaces_same_day_and_sorts_by_timestamp():
    old = [
        {"timestamp": "2026-12-12T00:00:00Z", "count": 2},
        {"timestamp": "2026-12-13T00:00:00Z", "count": 3},
    ]
    current = [
        {"timestamp": "2026-12-13T23:00:00Z", "count": 4},
        {"timestamp": "2026-12-14T00:00:00Z", "count": 5},
    ]

    assert merge_time_series(old, current) == [
        old[0], current[0], current[1],
    ]


@pytest.mark.asyncio
async def test_traffic_update_fetches_all_endpoints_and_persists_results(tmp_path: Path):
    class Response:
        def __init__(self, value):
            self.value = value

        def json(self):
            return self.value

        @staticmethod
        def raise_for_status():
            return None

    class Client:
        async def get(self, url):
            endpoint = url.rsplit("/", 1)[-1]
            values = {
                "views": {"views": [{"timestamp": "2026-12-14T00:00:00Z", "count": 10}]},
                "clones": {"clones": [{"timestamp": "2026-12-14T00:00:00Z", "count": 4}]},
                "referrers": [{"referrer": "example.test", "count": 2}],
                "paths": [{"path": "/LLMWikiNG", "count": 8}],
            }
            return Response(values[endpoint])

    await run_traffic_update(Client(), "https://api.example.test/repos/owner/repo", tmp_path)

    assert json.loads((tmp_path / "views.json").read_text(encoding="utf-8")) == [
        {"timestamp": "2026-12-14T00:00:00Z", "count": 10},
    ]
    assert json.loads((tmp_path / "clones.json").read_text(encoding="utf-8")) == [
        {"timestamp": "2026-12-14T00:00:00Z", "count": 4},
    ]
    assert json.loads((tmp_path / "referrers.json").read_text(encoding="utf-8"))[0]["count"] == 2
    assert json.loads((tmp_path / "paths.json").read_text(encoding="utf-8"))[0]["count"] == 8
