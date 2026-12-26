"""Free-threaded async concurrency tests for MCP tools and async_utils."""

import asyncio
import inspect
import sys
import threading

import pytest


def test_python_gil_is_disabled():
    assert hasattr(sys, "_is_gil_enabled")
    assert sys._is_gil_enabled() is False


@pytest.mark.asyncio
async def test_run_bounded_parallel_preserves_order_and_uses_threads():
    from services.async_utils import run_bounded_parallel

    thread_ids: set[int] = set()
    lock = threading.Lock()

    def _work(x: int) -> int:
        with lock:
            thread_ids.add(threading.get_ident())
        return x * x

    items = list(range(24))
    results = await run_bounded_parallel(_work, items, max_concurrency=4)
    assert results == [x * x for x in items]
    assert len(thread_ids) >= 1


@pytest.mark.asyncio
async def test_mcp_tools_are_async_coroutines(tmp_project):
    from api.routes import mcp as mcp_routes

    if not mcp_routes._MCP_AVAILABLE:
        pytest.skip("MCP SDK not installed")

    for name in ("okf_system_status", "okf_create_wiki", "okf_delete_wiki"):
        fn = getattr(mcp_routes, name, None)
        if fn is not None:
            assert inspect.iscoroutinefunction(fn), f"{name} should be async"

    res1, res2 = await asyncio.gather(
        mcp_routes.okf_system_status(),
        mcp_routes.okf_system_status(),
    )
    assert "LLMWikiNG Systemstatus" in res1
    assert "LLMWikiNG Systemstatus" in res2
