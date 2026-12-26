# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bounded offloading helpers for blocking application work."""

from functools import partial
import os
from typing import Any, Callable, TypeVar

import anyio

T = TypeVar("T")


async def run_blocking(func: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
    """Run blocking I/O in AnyIO's shared, capacity-limited worker pool.

    FastAPI/Starlette synchronous handlers use the same AnyIO limiter. Using
    this helper keeps async handlers responsive without creating a separate,
    unbounded queue of default-executor work for each subsystem.
    """
    call = partial(func, *args, **kwargs)
    return await anyio.to_thread.run_sync(call)


async def run_bounded_parallel(
    func: Callable[[Any], T],
    items: list[Any],
    max_concurrency: int | None = None,
) -> list[T]:
    """Run ``func(item)`` concurrently in worker threads with bounded capacity."""
    if not items:
        return []
    limit = max_concurrency if max_concurrency is not None else min(12, max(4, os.cpu_count() or 4))
    limiter = anyio.CapacityLimiter(max(1, limit))
    results: list[Any] = [None] * len(items)

    async def _worker(idx: int, item: Any) -> None:
        async with limiter:
            results[idx] = await anyio.to_thread.run_sync(func, item)

    async with anyio.create_task_group() as tg:
        for idx, item in enumerate(items):
            tg.start_soon(_worker, idx, item)
    return results
