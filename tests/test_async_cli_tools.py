# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Regression checks for asynchronous standalone maintenance tools."""

import importlib.util
from pathlib import Path

import pytest

from tools import api_ingest_client


@pytest.mark.asyncio
async def test_ingest_request_uses_async_httpx(monkeypatch):
    calls = []

    class Response:
        status_code = 201
        text = ""
        reason_phrase = "Created"

        @staticmethod
        def json():
            return {"ok": True}

    class AsyncClient:
        def __init__(self, **kwargs):
            calls.append(("init", kwargs))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def request(self, *args, **kwargs):
            calls.append((args, kwargs))
            return Response()

    monkeypatch.setattr(api_ingest_client.httpx, "AsyncClient", AsyncClient)
    result, status = await api_ingest_client.make_api_request(
        "https://example.test/ingest", method="POST", headers={"X-API-Key": "test"}, data={"text": "hello"}
    )

    assert (result, status) == ({"ok": True}, 201)
    assert calls[1][0] == ("POST", "https://example.test/ingest")
    assert calls[1][1]["data"] == {"text": "hello"}


def test_cleanup_groups_date_prefixed_names_without_remote_access():
    script = Path(__file__).resolve().parents[1] / "cleanup-raw-duplicates.py"
    spec = importlib.util.spec_from_file_location("cleanup_raw_duplicates", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.find_duplicates([
        "concept.md",
        "2026-12-13-concept.md",
        "2026-12-14-2026-12-13-concept.md",
        "other.md",
    ]) == {
        "concept.md": ["2026-12-13-concept.md", "2026-12-14-2026-12-13-concept.md"]
    }


@pytest.mark.asyncio
async def test_cleanup_requires_environment_before_network(monkeypatch):
    script = Path(__file__).resolve().parents[1] / "cleanup-raw-duplicates.py"
    spec = importlib.util.spec_from_file_location("cleanup_raw_duplicates_env", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.delenv("LLMWIKI_API_BASE_URL", raising=False)
    monkeypatch.delenv("LLMWIKI_API_KEY", raising=False)

    assert await module.run(apply=True) == 2
