import asyncio
from collections.abc import Awaitable
from typing import Any


async def connect_provider_pair(*connections: Awaitable[Any]) -> None:
    """Connect providers together, always cancelling and awaiting a failed sibling."""
    tasks = {asyncio.create_task(connection) for connection in connections}
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
    failure = next(
        (
            task.exception()
            for task in done
            if not task.cancelled() and task.exception() is not None
        ),
        None,
    )
    if failure is not None:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        raise failure
    if pending:
        await asyncio.gather(*pending)
