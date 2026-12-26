"""Tests for adaptive multi-core worker scaling under free-threaded Python."""

import sys

import pytest


def test_similarity_worker_count_bounded():
    from services.quality import _SIMILARITY_WORKER_COUNT

    assert sys._is_gil_enabled() is False
    assert 4 <= _SIMILARITY_WORKER_COUNT <= 24


@pytest.mark.asyncio
async def test_run_bounded_parallel_high_concurrency_batch():
    from services.async_utils import run_bounded_parallel

    items = list(range(64))
    results = await run_bounded_parallel(lambda x: x + 1, items)
    assert results == [x + 1 for x in items]
