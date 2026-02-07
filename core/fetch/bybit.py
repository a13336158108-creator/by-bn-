from core.fetch.http import fetch_json

BASE = "https://api.bybit.com"

async def fetch_all_bybit_symbols():
    d = await fetch_json(
        f"{BASE}/v5/market/instruments-info",
        {"category": "linear"}
    )
    return [
        s["symbol"] for s in d["result"]["list"]
        if s["status"] == "Trading"
    ]

async def fetch_book_bybit(symbol):
    d = await fetch_json(
        f"{BASE}/v5/market/tickers",
        {"category": "linear", "symbol": symbol}
    )
    item = d["result"]["list"][0]
    bid = float(item["bid1Price"])
    ask = float(item["ask1Price"])
    mid = (bid + ask) / 2
    return bid, ask, mid

async def fetch_funding_bybit(symbol):
    d = await fetch_json(
        f"{BASE}/v5/market/tickers",
        {"category": "linear", "symbol": symbol}
    )
    return float(d["result"]["list"][0]["fundingRate"])

async def fetch_oi_bybit(symbol):
    d = await fetch_json(
        f"{BASE}/v5/market/open-interest",
        {"category": "linear", "symbol": symbol, "intervalTime": "5min"}
    )
    return float(d["result"]["list"][0]["openInterest"])

async def fetch_volume_bybit(symbol):
    d = await fetch_json(
        f"{BASE}/v5/market/tickers",
        {"category": "linear", "symbol": symbol}
    )
    return float(d["result"]["list"][0]["turnover24h"])

async def fetch_index_bybit(symbol):
    d = await fetch_json(
        f"{BASE}/v5/market/tickers",
        {"category": "linear", "symbol": symbol}
    )
    return float(d["result"]["list"][0]["indexPrice"])
