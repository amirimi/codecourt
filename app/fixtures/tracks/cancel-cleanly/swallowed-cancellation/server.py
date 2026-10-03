import asyncio


async def shut_down(streams: set[asyncio.Task]) -> None:
    for stream in streams:
        stream.cancel()
    await asyncio.gather(*streams, return_exceptions=True)
