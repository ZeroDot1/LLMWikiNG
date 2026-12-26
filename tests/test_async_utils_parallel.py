"""Unit tests for run_bounded_parallel under free-threaded Python 3.15."""

import sys
import pytest

from services.async_utils import run_bounded_parallel


@pytest.mark.asyncio
async def test_run_bounded_parallel_preserves_order():
    assert sys._is_gil_enabled() is False
    assert await run_bounded_parallel(lambda x: x * 2, []) == []
    res = await run_bounded_parallel(lambda x: x * 3, [1, 2, 3, 4, 5], max_concurrency=3)
    assert res == [3, 6, 9, 12, 15]
