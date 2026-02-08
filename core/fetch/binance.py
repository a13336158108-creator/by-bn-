from core.fetch.http import fetch_json

BASE = "https://fapi.binance.com"

async def fetch_premium_index_binance(symbol):
    d = await fetch_json(f"{BASE}/fapi/v1/premiumIndex", {"symbol": symbol})
    return {
        "funding_rate": float(d["lastFundingRate"]),
        "index_price": float(d["indexPrice"]),
    }

async def fetch_all_binance_symbols():
    d = await fetch_json(f"{BASE}/fapi/v1/exchangeInfo")
    return [
        s["symbol"] for s in d["symbols"]
        if s["quoteAsset"] == "USDT" and s["status"] == "TRADING"
    ]

async def fetch_book_binance(symbol):
    d = await fetch_json(
        f"{BASE}/fapi/v1/ticker/bookTicker",
        {"symbol": symbol}
    )
    bid = float(d["bidPrice"])
    ask = float(d["askPrice"])
    mid = (bid + ask) / 2
    return bid, ask, mid

async def fetch_funding_binance(symbol):
    data = await fetch_premium_index_binance(symbol)
    return data["funding_rate"]

async def fetch_oi_binance(symbol):
    d = await fetch_json(f"{BASE}/fapi/v1/openInterest", {"symbol": symbol})
    return float(d["openInterest"])

async def fetch_volume_binance(symbol):
    d = await fetch_json(f"{BASE}/fapi/v1/ticker/24hr", {"symbol": symbol})
    return float(d["quoteVolume"])
