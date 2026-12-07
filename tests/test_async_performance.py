"""Runtime checks for the bounded async offloading primitives."""

import asyncio
import gc
import threading
import time
import weakref
from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.mark.asyncio
async def test_run_blocking_keeps_event_loop_responsive():
    from services.async_utils import run_blocking

    started = asyncio.create_task(run_blocking(time.sleep, 0.1))
    await asyncio.sleep(0.01)

    assert not started.done(), "blocking sleep ran on the event loop"
    await started


def test_wiki_page_trail_lookup_does_not_block_event_loop(monkeypatch, wiki_with_pages):
    import time
    from starlette.requests import Request
    from api.routes import pages

    started = threading.Event()

    def slow_trails(_wiki):
        started.set()
        time.sleep(0.15)
        return []

    monkeypatch.setattr(pages, "get_wiki_trails", slow_trails)
    monkeypatch.setattr(pages, "render", lambda _request, _template, **context: context)
    request = Request({
        "type": "http", "method": "GET", "path": "/LLMWikiNG/wiki/main/python",
        "query_string": b"", "headers": [], "scheme": "http",
        "server": ("test", 80), "client": ("127.0.0.1", 1234), "root_path": "",
    })

    async def exercise_page_render():
        page_task = asyncio.create_task(pages._render_page("main", "python", request))
        tick_started = time.perf_counter()
        await asyncio.sleep(0.02)
        tick_elapsed = time.perf_counter() - tick_started
        try:
            assert tick_elapsed < 0.1, "wiki trail disk scan blocked the event loop"
            deadline = asyncio.get_running_loop().time() + 1
            while not started.is_set() and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(0.005)
            assert started.is_set(), "wiki trail lookup did not start"
        finally:
            await page_task

    asyncio.run(exercise_page_render())


@pytest.mark.asyncio
async def test_tag_autocomplete_offloads_tag_index_scan(monkeypatch):
    import time as time_module
    from starlette.requests import Request
    import services.tags as tags
    from api.routes.pages import search_tags_autocomplete

    def slow_tag_scan(_wiki):
        time_module.sleep(0.1)
        return [{"tag": "python", "count": 1, "pages": []}]

    monkeypatch.setattr(tags, "list_all_tags", slow_tag_scan)
    request = Request({"type": "http", "query_string": b"q=py", "headers": []})
    task = asyncio.create_task(search_tags_autocomplete(request))
    await asyncio.sleep(0.01)

    assert not task.done(), "tag-index filesystem work blocked the event loop"
    response = await task
    assert response.status_code == 200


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


def test_matrix_query_limit_is_shared_across_event_loops():
    from services.matrix_searcher import MATRIX_MAX_CONCURRENT_READS, _global_query_semaphore

    active = 0
    peak = 0
    state_lock = threading.Lock()

    # Each worker creates an independent event loop, as sync wrappers and
    # short-lived clients can do. The process-wide bound must span all of them.
    def run_group():
        async def group():
            await asyncio.gather(*(query() for _ in range(32)))
        async def query():
            nonlocal active, peak
            async with _global_query_semaphore():
                with state_lock:
                    active += 1
                    peak = max(peak, active)
                await asyncio.sleep(0.01)
                with state_lock:
                    active -= 1
        asyncio.run(group())

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _index: run_group(), range(4)))

    assert 1 < peak <= MATRIX_MAX_CONCURRENT_READS


def test_matrix_query_slots_do_not_keep_closed_event_loops_alive():
    from services.matrix_searcher import _global_query_semaphore

    loop_refs = []
    for _ in range(50):
        loop = asyncio.new_event_loop()
        loop_refs.append(weakref.ref(loop))

        async def acquire_once():
            async with _global_query_semaphore():
                pass

        loop.run_until_complete(acquire_once())
        loop.close()
        del loop

    gc.collect()
    assert all(loop_ref() is None for loop_ref in loop_refs)


@pytest.mark.asyncio
async def test_matrix_index_queue_is_bounded_and_async_producers_wait():
    from services.matrix_indexer import MatrixIndexer

    indexer = MatrixIndexer(data_root="/tmp/llmwiking-bounded-queue-test")
    indexer._running = True
    for number in range(indexer.MAX_PENDING_JOBS):
        assert indexer.index_document("bench", str(number), "title", "content")

    assert indexer._write_queue.qsize() == indexer.MAX_PENDING_JOBS
    assert indexer.index_document("bench", "overflow", "title", "content") is False

    pending = asyncio.create_task(
        indexer.index_document_async("bench", "async", "title", "content")
    )
    await asyncio.sleep(0)
    assert not pending.done()
    indexer._write_queue.get_nowait()
    indexer._write_queue.task_done()
    assert await pending is True
    assert indexer._write_queue.qsize() == indexer.MAX_PENDING_JOBS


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
