def calc_spread(bybit_ask, binance_bid):
    if bybit_ask <= 0 or binance_bid <= 0:
        return 0.0
    mid = (bybit_ask + binance_bid) / 2
    if mid == 0:
        return 0.0
    return (bybit_ask - binance_bid) / mid


def calc_book_spread(bid, ask):
    if bid <= 0 or ask <= 0 or ask < bid:
        return 0.0
    mid = (bid + ask) / 2
    if mid == 0:
        return 0.0
    return (ask - bid) / mid
