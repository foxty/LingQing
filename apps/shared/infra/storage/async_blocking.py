"""Run ``ObjectStore`` coroutines from synchronous call sites (e.g. workspace fs I/O)."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

_T = TypeVar("_T")

_OBJECT_STORE_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="object-store-sync")


def run_object_store_coroutine(coro: Coroutine[object, object, _T]) -> _T:
    """Await an object-store coroutine from sync code, including inside a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    future = _OBJECT_STORE_EXECUTOR.submit(asyncio.run, coro)
    return future.result()
