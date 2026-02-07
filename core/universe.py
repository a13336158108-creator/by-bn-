import asyncio

from core.fetch.binance import (
    fetch_all_binance_symbols,
    fetch_volume_binance,
)
from core.fetch.bybit import (
    fetch_all_bybit_symbols,
    fetch_volume_bybit,
)

MIN_24H_VOLUME = 20_000_000
EXCLUDE = {"BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT"}

# ---------- 带 timeout 的安全 await ----------
async def safe_await(coro, timeout=5, default=None):
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except Exception:
        return default


async def get_universe():
    # ===== 并行获取 symbol 列表 =====
    b1, b2 = await asyncio.gather(
        safe_await(fetch_all_binance_symbols(), default=[]),
        safe_await(fetch_all_bybit_symbols(), default=[]),
    )

    if not b1 or not b2:
        print("[universe] symbol list empty, fallback")
        return []

    symbols = list(set(b1) & set(b2) - EXCLUDE)

    # ===== 并行过滤 volume（限制并发）=====
    sem = asyncio.Semaphore(10)
    out = []

    async def check_symbol(s):
        async with sem:
            v_bn, v_b = await asyncio.gather(
                safe_await(fetch_volume_binance(s), timeout=5),
                safe_await(fetch_volume_bybit(s), timeout=5),
            )
            if v_bn and v_b and min(v_bn, v_b) >= MIN_24H_VOLUME:
                return s
            return None

    tasks = [check_symbol(s) for s in symbols]

    for coro in asyncio.as_completed(tasks):
        res = await coro
        if res:
            out.append(res)

    print(f"[universe] ready: {len(out)} symbols")
    return sorted(out)
