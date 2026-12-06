"""Runtime checks for the bounded async offloading primitives."""

import asyncio
import time

import pytest


@pytest.mark.asyncio
async def test_run_blocking_keeps_event_loop_responsive():
    from services.async_utils import run_blocking

    started = asyncio.create_task(run_blocking(time.sleep, 0.1))
    await asyncio.sleep(0.01)

    assert not started.done(), "blocking sleep ran on the event loop"
    await started


@pytest.mark.asyncio
async def test_matrix_query_semaphore_bounds_concurrent_work():
    from services.matrix_searcher import _global_query_semaphore

    active = 0
    peak = 0
    lock = asyncio.Lock()

    async def query():
        nonlocal active, peak
        async with _global_query_semaphore():
            async with lock:
                active += 1
                peak = max(peak, active)
            await asyncio.sleep(0.005)
            async with lock:
                active -= 1

    await asyncio.gather(*(query() for _ in range(80)))
    assert peak <= 32
    assert peak > 1


@pytest.mark.asyncio
async def test_sync_reuses_server_matrix_indexer(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import core.config as config
    import services.sync as sync
    from services.wiki import run_sync_async

    indexer = SimpleNamespace(_running=True)
    sync.register_background_sync_runtime(asyncio.get_running_loop(), indexer)
    monkeypatch.setattr(config, "load_app_config", lambda: {"enable_matrix": True})
    do_sync = AsyncMock(return_value={"matrix": True, "index": True})
    monkeypatch.setattr(sync, "do_matrix_sync_async", do_sync)
    try:
        result = await run_sync_async("main", force=True)
        assert result["matrix"] and result["index"]
        do_sync.assert_awaited_once_with("main", force=True, matrix_indexer=indexer)
    finally:
        sync.register_background_sync_runtime(None, None)


@pytest.mark.asyncio
async def test_api_backup_compression_does_not_block_event_loop(monkeypatch, tmp_path):
    from unittest.mock import AsyncMock

    import api.routes.api as api_routes
    import services.backup as backup
    from services.async_utils import run_blocking

    monkeypatch.setattr(api_routes, "run_blocking", run_blocking)
    monkeypatch.setattr(api_routes, "log_action_async", AsyncMock())
    monkeypatch.setattr(backup, "create_backup_xz", lambda: (time.sleep(0.1), tmp_path / "sample.tar.xz")[1])

    task = asyncio.create_task(api_routes.api_create_backup(admin={"id": "admin", "username": "admin"}))
    await asyncio.sleep(0.01)
    assert not task.done(), "backup route returned before its worker operation completed"
    response = await task
    assert response["filename"] == "sample.tar.xz"
