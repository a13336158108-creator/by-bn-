import asyncio
import time
import json
import os
import math

from core.universe import get_universe
from core.spread_direction import calc_sds
from core.confirm_state import update_confirm
from core.price_spread import calc_book_spread, calc_spread

from core.fetch.bybit import (
    fetch_book_bybit,
    fetch_funding_bybit,
    fetch_index_bybit,
    fetch_oi_bybit,
    fetch_volume_bybit,
)
from core.fetch.binance import (
    fetch_book_binance,
    fetch_funding_binance,
    fetch_oi_binance,
    fetch_volume_binance,
)
from core.fetch.index import fetch_index_price


STATE = {}
DIVERGE_STATE = {}
OUT = "data/snapshot.json"
TOP5_OUT = "data/top5.json"

PREDICT_MAX_PCT = 0.01
DIVERGE_PCT = 0.03
DIVERGE_MIN_SEC = 5
DRAWDOWN_PCT = 0.015
CONVERGE_HOLD_SEC = 5
TOP_N = 5
CONFIG_PATH = "data/config.json"
DEFAULT_CONFIG = {
    "predict_max_pct": PREDICT_MAX_PCT,
    "diverge_pct": DIVERGE_PCT,
    "diverge_min_sec": DIVERGE_MIN_SEC,
    "drawdown_pct": DRAWDOWN_PCT,
    "converge_hold_sec": CONVERGE_HOLD_SEC,
}


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for key in cfg:
                val = data.get(key, cfg[key])
                if isinstance(val, (int, float)):
                    cfg[key] = val
    except Exception:
        return cfg
    return cfg


async def scan():
    universe = await get_universe()
    rows = []
    scan_ts = time.time()
    config = load_config()
    predict_max_pct = float(config.get("predict_max_pct", PREDICT_MAX_PCT))
    diverge_pct = float(config.get("diverge_pct", DIVERGE_PCT))
    diverge_min_sec = float(config.get("diverge_min_sec", DIVERGE_MIN_SEC))
    drawdown_pct = float(config.get("drawdown_pct", DRAWDOWN_PCT))
    converge_hold_sec = float(config.get("converge_hold_sec", CONVERGE_HOLD_SEC))

    for symbol in universe:
        # ===== 默认完整结构（关键）=====
        row = {
            "symbol": symbol,
            "spread_mid_pct": 0.0,
            "spread_delta_pct": 0.0,
            "spread_exec_pct": 0.0,
            "SDS": 0.0,
            "raw_state": "NEUTRAL",
            "confirmed_state": None,
            "expand_duration": 0,
            "converge_duration": 0,
            "volume": 0.0,
            "volume_bybit": 0.0,
            "volume_binance": 0.0,
            "bybit_ask": 0.0,
            "binance_bid": 0.0,
            "spread": 0.0,
            "stage": "NEUTRAL",
            "diverged": False,
            "max_spread_pct": 0.0,
            "diverge_duration": 0,
            "diverge_hint": None,
            "converge_signal": None,
            "rank_score": None,
            "rank": None,
            "liquidity_score": None,
            "book_quality_score": None,
            "rank_sds": None,
            "rank_liq": None,
            "rank_book": None,
            "rank_components": None,
        }

        try:
            # ===== 并行抓盘口 =====
            (bid_b, ask_b, mid_b), (bid_bn, ask_bn, mid_bn) = await asyncio.gather(
                fetch_book_bybit(symbol),
                fetch_book_binance(symbol),
            )

            # ===== 并行抓结构数据 =====
            funding_b, funding_bn, oi_b, oi_bn, vol_b, vol_bn, index_b, index_bn = await asyncio.gather(
                fetch_funding_bybit(symbol),
                fetch_funding_binance(symbol),
                fetch_oi_bybit(symbol),
                fetch_oi_binance(symbol),
                fetch_volume_bybit(symbol),
                fetch_volume_binance(symbol),
                fetch_index_bybit(symbol),
                fetch_index_price(symbol),
            )

            symbol_ts = time.time()
            spread = calc_spread(ask_b, bid_bn)
            spread_pct = spread * 100
            book_spread_b = calc_book_spread(bid_b, ask_b)
            book_spread_bn = calc_book_spread(bid_bn, ask_bn)
            book_spread_total = book_spread_b + book_spread_bn
            book_quality = min(-math.log10(max(book_spread_total, 1e-8)), 6.0)
            volume_combined = min(vol_b, vol_bn)
            oi_b_notional = oi_b * mid_b
            oi_bn_notional = oi_bn * mid_bn

            prev = STATE.get(symbol)
            spread_delta = spread - prev["spread"] if prev else 0.0

            x = {
                "ts": symbol_ts,
                "spread": spread,
                "bybit_ask": ask_b,
                "binance_bid": bid_bn,
                "bybit_mid": mid_b,
                "binance_mid": mid_bn,
                "funding_b": funding_b,
                "funding_bn": funding_bn,
                "oi_b": oi_b_notional,
                "oi_bn": oi_bn_notional,
                "volume": volume_combined,
                "volume_b": vol_b,
                "volume_bn": vol_bn,
                "index_b": index_b,
                "index_bn": index_bn,
            }

            if prev:
                SDS, raw_state = calc_sds(x, prev)
            else:
                SDS, raw_state = 0.0, "NEUTRAL"

            confirm = update_confirm(symbol, raw_state, symbol_ts)
            STATE[symbol] = x

            dstate = DIVERGE_STATE.setdefault(symbol, {
                "diverged": False,
                "start_ts": None,
                "max_spread": 0.0,
                "max_ts": None,
                "converge_start_ts": None,
            })

            if spread >= diverge_pct:
                if dstate["start_ts"] is None:
                    dstate["start_ts"] = symbol_ts
                if not dstate["diverged"] and symbol_ts - dstate["start_ts"] >= diverge_min_sec:
                    dstate["diverged"] = True
                    dstate["max_spread"] = spread
                    dstate["max_ts"] = symbol_ts
            elif not dstate["diverged"]:
                dstate["start_ts"] = None

            if dstate["diverged"] and spread > dstate["max_spread"]:
                dstate["max_spread"] = spread
                dstate["max_ts"] = symbol_ts

            diverged_flag = dstate["diverged"]
            drawdown = dstate["max_spread"] - spread if dstate["diverged"] else 0.0
            converge_condition = spread <= predict_max_pct or drawdown >= drawdown_pct
            if dstate["diverged"] and converge_condition:
                if dstate["converge_start_ts"] is None:
                    dstate["converge_start_ts"] = symbol_ts
            else:
                dstate["converge_start_ts"] = None

            converge_ready = (
                dstate["converge_start_ts"] is not None
                and (symbol_ts - dstate["converge_start_ts"]) >= converge_hold_sec
            )
            converge_signal = (
                dstate["diverged"]
                and confirm["confirmed"] == "CONVERGE_CONFIRMED"
                and converge_ready
            )

            if converge_signal:
                stage = "CONVERGE_CONFIRMED"
            elif dstate["diverged"] and converge_condition:
                stage = "CONVERGING"
            elif spread < 0:
                stage = "NEGATIVE"
            elif dstate["diverged"]:
                stage = "DIVERGED"
            elif spread <= predict_max_pct:
                stage = "PREDICT"
            elif spread < diverge_pct:
                stage = "EXPANDING"
            else:
                stage = "DIVERGE_PENDING"

            diverge_hint = None
            if dstate["diverged"]:
                if confirm["confirmed"] == "EXPAND_CONFIRMED" or raw_state == "EXPAND":
                    diverge_hint = "EXPAND_MOMENTUM"
                else:
                    diverge_hint = "CONVERGE_WARNING"

            if converge_signal:
                dstate["diverged"] = False
                dstate["start_ts"] = None
                dstate["max_spread"] = spread
                dstate["max_ts"] = symbol_ts
                dstate["converge_start_ts"] = None

            liquidity_score = math.log10(max(volume_combined, 1))

            # ===== 覆盖默认值 =====
            row.update({
                "spread_mid_pct": round(spread_pct, 4),
                "spread_delta_pct": round(spread_delta * 100, 4),
                "spread_exec_pct": round(spread_pct, 4),
                "SDS": round(SDS, 3),
                "raw_state": raw_state,
                "confirmed_state": confirm["confirmed"],
                "expand_duration": int(symbol_ts - confirm["expand_start"]) if confirm["expand_start"] else 0,
                "converge_duration": int(symbol_ts - confirm["converge_start"]) if confirm["converge_start"] else 0,
                "volume": volume_combined,
                "volume_bybit": vol_b,
                "volume_binance": vol_bn,
                "bybit_ask": ask_b,
                "binance_bid": bid_bn,
                "spread": spread,
                "stage": stage,
                "diverged": diverged_flag,
                "max_spread_pct": round(dstate["max_spread"] * 100, 4),
                "diverge_duration": int(symbol_ts - dstate["start_ts"]) if dstate["start_ts"] else 0,
                "diverge_hint": diverge_hint,
                "converge_signal": "CONVERGE_CONFIRMED" if converge_signal else None,
                "rank_score": None,
                "rank": None,
                "liquidity_score": round(liquidity_score, 4),
                "book_quality_score": round(book_quality, 6),
            })

        except Exception as exc:
            print(f"[scan] {symbol} error: {type(exc).__name__}: {exc}")

        rows.append(row)

    candidates = [
        r for r in rows
        if r.get("stage") == "PREDICT"
        and r.get("SDS") is not None
        and r.get("SDS") > 0
        and (r.get("raw_state") == "EXPAND" or r.get("confirmed_state") == "EXPAND_CONFIRMED")
    ]

    if candidates:
        liq_vals = [r.get("liquidity_score") or 0 for r in candidates]
        book_vals = [r.get("book_quality_score") or 0 for r in candidates]
        liq_min, liq_max = min(liq_vals), max(liq_vals)
        book_min, book_max = min(book_vals), max(book_vals)

        def norm(value, vmin, vmax):
            if vmax <= vmin:
                return 0.5
            return (value - vmin) / (vmax - vmin)

        for r in candidates:
            sds_norm = max(0.0, min(1.0, (r["SDS"] + 1) / 2))
            liq_norm = norm(r.get("liquidity_score") or 0.0, liq_min, liq_max)
            book_norm = norm(r.get("book_quality_score") or 0.0, book_min, book_max)
            r["rank_sds"] = round(sds_norm, 4)
            r["rank_liq"] = round(liq_norm, 4)
            r["rank_book"] = round(book_norm, 4)
            r["rank_components"] = (
                f"sds={r['rank_sds']},liq={r['rank_liq']},book={r['rank_book']}"
            )
            r["rank_score"] = round(0.6 * sds_norm + 0.25 * liq_norm + 0.15 * book_norm, 6)

    top5 = sorted(
        [r for r in rows if r.get("rank_score") is not None],
        key=lambda r: r["rank_score"],
        reverse=True,
    )[:TOP_N]

    for idx, r in enumerate(top5, start=1):
        r["rank"] = idx

    os.makedirs("data", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)

    top5_out = {
        "ts": scan_ts,
        "rows": [
            {
                "rank": r.get("rank"),
                "symbol": r.get("symbol"),
                "bybit_ask": r.get("bybit_ask"),
                "binance_bid": r.get("binance_bid"),
                "spread_pct": r.get("spread_mid_pct"),
                "SDS": r.get("SDS"),
                "raw_state": r.get("raw_state"),
                "confirmed_state": r.get("confirmed_state"),
                "rank_score": r.get("rank_score"),
                "rank_sds": r.get("rank_sds"),
                "rank_liq": r.get("rank_liq"),
                "rank_book": r.get("rank_book"),
                "rank_components": r.get("rank_components"),
            }
            for r in top5
        ],
    }
    with open(TOP5_OUT, "w", encoding="utf-8") as f:
        json.dump(top5_out, f, indent=2)


async def main():
    print(">>> scan start")
    universe = await get_universe()
    print(f">>> universe size = {len(universe)}")
    while True:
        await scan()
        await asyncio.sleep(10)


asyncio.run(main())
