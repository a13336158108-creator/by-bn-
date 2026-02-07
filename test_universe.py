import asyncio

from core.fetch.binance import fetch_all_binance_symbols
from core.fetch.bybit import fetch_all_bybit_symbols

async def main():
    print("test 1: start binance symbols")
    b1 = await fetch_all_binance_symbols()
    print("test 1 done, count =", len(b1))

    print("test 2: start bybit symbols")
    b2 = await fetch_all_bybit_symbols()
    print("test 2 done, count =", len(b2))

if __name__ == "__main__":
    asyncio.run(main())
