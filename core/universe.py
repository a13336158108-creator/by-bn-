import asyncio
import json
import os
import time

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
UNIVERSE_CACHE_TTL_SEC = 300
VOLUME_TIMEOUT_SEC = 8
VOLUME_CACHE_TTL_SEC = 600
VOLUME_CACHE_PERSIST_SEC = 60
VOLUME_CACHE_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "data", "volume_cache.json")
)
_UNIVERSE_CACHE = {
    "ts": 0.0,
    "symbols": [],
}
_VOLUME_CACHE = {
    "binance": {},
    "bybit": {},
    "ts": {
        "binance": {},
        "bybit": {},
    },
}
_VOLUME_CACHE_LOADED = False
_VOLUME_CACHE_DIRTY = False
_VOLUME_CACHE_LAST_SAVE = 0.0

# ---------- 带 timeout 的安全 await ----------
async def safe_await(coro, timeout=5, default=None):
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except Exception:
        return default


def _load_volume_cache():
    global _VOLUME_CACHE_LOADED
    if _VOLUME_CACHE_LOADED:
        return
    _VOLUME_CACHE_LOADED = True
    try:
        with open(VOLUME_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return
        for side in ("binance", "bybit"):
            _VOLUME_CACHE[side] = dict(data.get(side, {}))
            ts_map = data.get("ts", {}).get(side, {})
            _VOLUME_CACHE["ts"][side] = dict(ts_map)
    except Exception:
        return


def _persist_volume_cache(now):
    global _VOLUME_CACHE_DIRTY, _VOLUME_CACHE_LAST_SAVE
    if not _VOLUME_CACHE_DIRTY:
        return
    if now - _VOLUME_CACHE_LAST_SAVE < VOLUME_CACHE_PERSIST_SEC:
        return
    os.makedirs(os.path.dirname(VOLUME_CACHE_PATH), exist_ok=True)
    tmp_path = f"{VOLUME_CACHE_PATH}.{os.getpid()}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(_VOLUME_CACHE, f, indent=2)
    os.replace(tmp_path, VOLUME_CACHE_PATH)
    _VOLUME_CACHE_DIRTY = False
    _VOLUME_CACHE_LAST_SAVE = now


async def get_universe(ttl_sec=UNIVERSE_CACHE_TTL_SEC):
    _load_volume_cache()
    now = time.time()
    cached = _UNIVERSE_CACHE["symbols"]
    if cached and now - _UNIVERSE_CACHE["ts"] < ttl_sec:
        return list(cached)

    # ===== 并行获取 symbol 列表 =====
    b1, b2 = await asyncio.gather(
        safe_await(fetch_all_binance_symbols(), default=[]),
        safe_await(fetch_all_bybit_symbols(), default=[]),
    )

    if not b1 or not b2:
        if cached:
            print("[universe] symbol list empty, use cached")
            _UNIVERSE_CACHE["ts"] = now
            return list(cached)
        print("[universe] symbol list empty, fallback")
        return []

    symbols = list(set(b1) & set(b2) - EXCLUDE)

    # ===== 并行过滤 volume（限制并发）=====
    sem = asyncio.Semaphore(10)
    out = []

    def cache_get(side, symbol):
        ts = _VOLUME_CACHE["ts"][side].get(symbol)
        if ts is None or now - ts > VOLUME_CACHE_TTL_SEC:
            return None
        return _VOLUME_CACHE[side].get(symbol)

    def cache_set(side, symbol, value):
        global _VOLUME_CACHE_DIRTY
        prev = _VOLUME_CACHE[side].get(symbol)
        _VOLUME_CACHE[side][symbol] = value
        _VOLUME_CACHE["ts"][side][symbol] = now
        if prev != value:
            _VOLUME_CACHE_DIRTY = True

    async def check_symbol(s):
        async with sem:
            v_bn, v_b = await asyncio.gather(
                safe_await(fetch_volume_binance(s), timeout=VOLUME_TIMEOUT_SEC),
                safe_await(fetch_volume_bybit(s), timeout=VOLUME_TIMEOUT_SEC),
            )

            if v_bn is not None:
                cache_set("binance", s, v_bn)
            else:
                v_bn = cache_get("binance", s)

            if v_b is not None:
                cache_set("bybit", s, v_b)
            else:
                v_b = cache_get("bybit", s)

            if v_bn is None or v_b is None:
                return None
            if min(v_bn, v_b) >= MIN_24H_VOLUME:
                return s
            return None

    tasks = [check_symbol(s) for s in symbols]

    for coro in asyncio.as_completed(tasks):
        res = await coro
        if res:
            out.append(res)

    _persist_volume_cache(now)

    if not out and cached:
        print("[universe] empty after filter, use cached")
        _UNIVERSE_CACHE["ts"] = now
        return list(cached)

    out_sorted = sorted(out)
    _UNIVERSE_CACHE["symbols"] = out_sorted
    _UNIVERSE_CACHE["ts"] = now
    print(f"[universe] ready: {len(out_sorted)} symbols")
    return list(out_sorted)
