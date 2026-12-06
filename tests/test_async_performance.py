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
