from core.fetch.http import fetch_json

async def fetch_index_price(symbol):
    d = await fetch_json(
        "https://fapi.binance.com/fapi/v1/premiumIndex",
        {"symbol": symbol}
    )
    return float(d["indexPrice"])
