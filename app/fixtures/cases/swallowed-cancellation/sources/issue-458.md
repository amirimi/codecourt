No library should be swallowing CancelledError exceptions unconditionally like that, it will just break other people's applications.

https://github.com/aio-libs/aiohttp-sse/blob/7fdb4321a8e7951c6b27b80746f29332af34ffa4/aiohttp_sse/__init__.py#L138-L146

The problem is that your program won't stop when you explicitly told it to stop.

```
async def my_task():
    while True:
        ...
        await sse_response.wait()

async def main():
    t = asyncio.create_task(my_task())
    await asyncio.sleep(0.5)
    t.cancel()
    with suppress(asyncio.CancelledError):
        await my_task()
```

This program will never exit.

_Originally posted by @Dreamsorcerer in https://github.com/aio-libs/aiohttp-sse/issues/456#issuecomment-1925751196_
