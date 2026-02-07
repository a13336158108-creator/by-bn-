import asyncio

import aiohttp

async def fetch_json(url, params=None, timeout_sec=15, retries=3, backoff_sec=0.5):
    last_exc = None
    for attempt in range(retries):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params, timeout=timeout_sec) as r:
                    r.raise_for_status()
                    return await r.json()
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            last_exc = exc
            if attempt < retries - 1:
                await asyncio.sleep(backoff_sec * (2**attempt))
                continue
            raise last_exc
