import asyncio

from gequbao_spider.crawler import run_with_concurrency_limit


def test_run_with_concurrency_limit_respects_max_workers() -> None:
    current = 0
    max_seen = 0
    lock = asyncio.Lock()

    async def worker(item: int, _slot: int) -> int:
        nonlocal current, max_seen
        async with lock:
            current += 1
            max_seen = max(max_seen, current)

        await asyncio.sleep(0.03)

        async with lock:
            current -= 1
        return item

    items = list(range(8))
    results = asyncio.run(run_with_concurrency_limit(items, 2, worker))

    assert results == items
    assert max_seen <= 2
