import asyncio

from core.fetch.http import fetch_json

BASE = "https://api.bybit.com"

def _funding_interval_minutes(value):
    if value is None:
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None

async def fetch_ticker_bybit(symbol, retries=2, backoff_sec=0.2):
    last_exc = None
    for attempt in range(retries):
        try:
            d = await fetch_json(
                f"{BASE}/v5/market/tickers",
                {"category": "linear", "symbol": symbol}
            )
            items = d.get("result", {}).get("list", [])
            if not items:
                raise ValueError("empty ticker list")
            item = items[0]
            bid = float(item["bid1Price"])
            ask = float(item["ask1Price"])
            mid = (bid + ask) / 2
            return {
                "bid": bid,
                "ask": ask,
                "mid": mid,
                "funding_rate": float(item["fundingRate"]),
                "volume": float(item["turnover24h"]),
                "index_price": float(item["indexPrice"]),
            }
        except Exception as exc:
            last_exc = exc
            if attempt < retries - 1:
                await asyncio.sleep(backoff_sec * (2 ** attempt))
                continue
            raise last_exc

async def fetch_all_bybit_symbols():
    d = await fetch_json(
        f"{BASE}/v5/market/instruments-info",
        {"category": "linear"}
    )
    return [
        s["symbol"] for s in d["result"]["list"]
        if s["status"] == "Trading"
        and _funding_interval_minutes(s.get("fundingInterval")) not in (8, 480)
    ]

async def fetch_book_bybit(symbol):
    ticker = await fetch_ticker_bybit(symbol)
    return ticker["bid"], ticker["ask"], ticker["mid"]

async def fetch_funding_bybit(symbol):
    ticker = await fetch_ticker_bybit(symbol)
    return ticker["funding_rate"]

async def fetch_oi_bybit(symbol, retries=2, backoff_sec=0.2):
    last_exc = None
    for attempt in range(retries):
        try:
            d = await fetch_json(
                f"{BASE}/v5/market/open-interest",
                {"category": "linear", "symbol": symbol, "intervalTime": "5min"}
            )
            items = d.get("result", {}).get("list", [])
            if not items:
                raise ValueError("empty open-interest list")
            return float(items[0]["openInterest"])
        except Exception as exc:
            last_exc = exc
            if attempt < retries - 1:
                await asyncio.sleep(backoff_sec * (2 ** attempt))
                continue
            raise last_exc

async def fetch_volume_bybit(symbol):
    ticker = await fetch_ticker_bybit(symbol)
    return ticker["volume"]

async def fetch_index_bybit(symbol):
    ticker = await fetch_ticker_bybit(symbol)
    return ticker["index_price"]
