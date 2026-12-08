"""并发辅助：阻塞调用必须进线程池，禁止阻塞事件循环（REQ-S2-06）。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

T = TypeVar("T")


async def run_blocking(fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    return await asyncio.to_thread(fn, *args, **kwargs)


async def measure_loop_blocking(work: Awaitable[Any], tick: float = 0.005) -> float:
    """测事件循环最大停顿：辅助测试断言阻塞时间 < 50ms。"""
    max_gap = 0.0
    last = time.perf_counter()
    task = asyncio.ensure_future(work)
    while not task.done():
        await asyncio.sleep(tick)
        now = time.perf_counter()
        max_gap = max(max_gap, now - last)
        last = now
    await task
    return max_gap
