import asyncio
import json
import math
import os
import time

from core.universe import get_universe
from core.spread_direction import calc_sds
from core.confirm_state import update_confirm
from core.price_spread import calc_book_spread, calc_spread
from core.fetch.bybit import (
    fetch_oi_bybit,
    fetch_ticker_bybit,
)
from core.fetch.binance import (
    fetch_book_binance,
    fetch_oi_binance,
    fetch_premium_index_binance,
    fetch_volume_binance,
)


STATE = {}
DIVERGE_STATE = {}
SDS_STATE = {}
TOP_STATE = {}
OUT = "data/snapshot.json"
TOP5_OUT = "data/top5.json"

PREDICT_MAX_PCT = 0.01
DIVERGE_PCT = 0.03
DIVERGE_MIN_SEC = 5
DRAWDOWN_PCT = 0.015
CONVERGE_HOLD_SEC = 5
TOP_N = 5
CONFIG_PATH = "data/config.json"
SCAN_CONCURRENCY = 8
SDS_SMOOTH_ALPHA = 0.2
TOP_ENTRY_HITS = 2
TOP_EXIT_MISSES = 3
TOP_MIN_HOLD_SEC = 30
TOP_SCORE_EMA_SEC = 30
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


def calc_book_quality(book_spread_total):
    if book_spread_total <= 0:
        return 0.0
    return min(-math.log10(book_spread_total), 6.0)


def atomic_write_json(path, data):
    tmp_path = f"{path}.{os.getpid()}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp_path, path)


def cleanup_states(active_symbols):
    for symbol in list(STATE):
        if symbol not in active_symbols:
            del STATE[symbol]
    for symbol in list(DIVERGE_STATE):
        if symbol not in active_symbols:
            del DIVERGE_STATE[symbol]
    for symbol in list(SDS_STATE):
        if symbol not in active_symbols:
            del SDS_STATE[symbol]
    for symbol in list(TOP_STATE):
        if symbol not in active_symbols:
            del TOP_STATE[symbol]


def smooth_sds(symbol, raw_sds, alpha=SDS_SMOOTH_ALPHA):
    prev = SDS_STATE.get(symbol)
    if prev is None:
        ema = raw_sds
    else:
        ema = alpha * raw_sds + (1 - alpha) * prev
    SDS_STATE[symbol] = ema
    return ema


def _update_score_ema(st, score, now):
    prev = st.get("score_ema")
    ts_prev = st.get("score_ts")
    if ts_prev is None:
        ts_prev = now
    dt = max(1e-3, now - ts_prev)
    alpha = 1 - math.exp(-dt / TOP_SCORE_EMA_SEC)
    if prev is None:
        ema = score
    else:
        ema = prev + alpha * (score - prev)
    st["score_ema"] = ema
    st["score_ts"] = now


def update_top_state(rows, candidates, now):
    candidate_set = {r.get("symbol") for r in candidates}
    row_map = {r.get("symbol"): r for r in rows if r.get("symbol")}

    for symbol, row in row_map.items():
        st = TOP_STATE.setdefault(symbol, {
            "hits": 0,
            "misses": 0,
            "displayed": False,
            "display_start": None,
            "score_ema": None,
            "score_ts": None,
        })

        if symbol in candidate_set:
            st["hits"] += 1
            st["misses"] = 0
        else:
            st["hits"] = 0
            st["misses"] += 1

        score = row.get("rank_score")
        if score is not None:
            _update_score_ema(st, score, now)

    for symbol, st in TOP_STATE.items():
        if st["displayed"]:
            if st["misses"] >= TOP_EXIT_MISSES:
                if st["display_start"] is not None and now - st["display_start"] >= TOP_MIN_HOLD_SEC:
                    st["displayed"] = False
                    st["display_start"] = None

    displayed = [s for s, st in TOP_STATE.items() if st["displayed"]]
    slots = max(0, TOP_N - len(displayed))
    if slots > 0:
        eligible = [
            s for s, st in TOP_STATE.items()
            if not st["displayed"] and st["hits"] >= TOP_ENTRY_HITS
        ]
        eligible_sorted = sorted(
            eligible,
            key=lambda s: TOP_STATE[s].get("score_ema") or -1,
            reverse=True,
        )
        for s in eligible_sorted[:slots]:
            st = TOP_STATE[s]
            st["displayed"] = True
            st["display_start"] = now
            displayed.append(s)

    displayed_sorted = sorted(
        displayed,
        key=lambda s: TOP_STATE[s].get("score_ema") or -1,
        reverse=True,
    )
    return displayed_sorted, row_map


async def scan_symbol(
    symbol,
    *,
    predict_max_pct,
    diverge_pct,
    diverge_min_sec,
    drawdown_pct,
    converge_hold_sec,
    sem,
):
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
        "top_hits": None,
        "top_misses": None,
        "top_displayed": None,
        "top_hold_remaining": None,
    }

    try:
        async with sem:
            ticker_b, book_bn, premium_bn, oi_b, oi_bn, vol_bn = await asyncio.gather(
                fetch_ticker_bybit(symbol),
                fetch_book_binance(symbol),
                fetch_premium_index_binance(symbol),
                fetch_oi_bybit(symbol),
                fetch_oi_binance(symbol),
                fetch_volume_binance(symbol),
            )
    except Exception as exc:
        print(f"[scan] {symbol} error: {type(exc).__name__}: {exc}")
        return row

    symbol_ts = time.time()
    bid_b = ticker_b["bid"]
    ask_b = ticker_b["ask"]
    mid_b = ticker_b["mid"]
    bid_bn, ask_bn, mid_bn = book_bn
    funding_b = ticker_b["funding_rate"]
    funding_bn = premium_bn["funding_rate"]
    index_b = ticker_b["index_price"]
    index_bn = premium_bn["index_price"]
    vol_b = ticker_b["volume"]

    spread_exec = calc_spread(ask_b, bid_bn)
    spread_mid = calc_spread(mid_b, mid_bn)
    spread_exec_pct = spread_exec * 100
    spread_mid_pct = spread_mid * 100
    book_spread_b = calc_book_spread(bid_b, ask_b)
    book_spread_bn = calc_book_spread(bid_bn, ask_bn)
    book_spread_total = book_spread_b + book_spread_bn
    book_quality = calc_book_quality(book_spread_total)
    volume_combined = min(vol_b, vol_bn)
    oi_b_notional = oi_b * mid_b
    oi_bn_notional = oi_bn * mid_bn

    prev = STATE.get(symbol)
    spread_delta = spread_exec - prev["spread"] if prev else 0.0

    x = {
        "ts": symbol_ts,
        "spread": spread_exec,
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
        SDS_raw, raw_state = calc_sds(x, prev)
    else:
        SDS_raw, raw_state = 0.0, "NEUTRAL"

    SDS = smooth_sds(symbol, SDS_raw)

    confirm = update_confirm(symbol, raw_state, symbol_ts)
    STATE[symbol] = x

    dstate = DIVERGE_STATE.setdefault(symbol, {
        "diverged": False,
        "start_ts": None,
        "max_spread": 0.0,
        "max_ts": None,
        "converge_start_ts": None,
    })

    if spread_exec >= diverge_pct:
        if dstate["start_ts"] is None:
            dstate["start_ts"] = symbol_ts
        if not dstate["diverged"] and symbol_ts - dstate["start_ts"] >= diverge_min_sec:
            dstate["diverged"] = True
            dstate["max_spread"] = spread
            dstate["max_ts"] = symbol_ts
    elif not dstate["diverged"]:
        dstate["start_ts"] = None

    if dstate["diverged"] and spread_exec > dstate["max_spread"]:
        dstate["max_spread"] = spread_exec
        dstate["max_ts"] = symbol_ts

    diverged_flag = dstate["diverged"]
    drawdown = dstate["max_spread"] - spread_exec if dstate["diverged"] else 0.0
    converge_condition = spread_exec <= predict_max_pct or drawdown >= drawdown_pct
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
    elif spread_exec < 0:
        stage = "NEGATIVE"
    elif dstate["diverged"]:
        stage = "DIVERGED"
    elif spread_exec <= predict_max_pct:
        stage = "PREDICT"
    elif spread_exec < diverge_pct:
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
        dstate["max_spread"] = spread_exec
        dstate["max_ts"] = symbol_ts
        dstate["converge_start_ts"] = None

    liquidity_score = math.log10(max(volume_combined, 1))

    row.update({
        "spread_mid_pct": round(spread_mid_pct, 4),
        "spread_delta_pct": round(spread_delta * 100, 4),
        "spread_exec_pct": round(spread_exec_pct, 4),
        "SDS": round(SDS, 3),
        "SDS_raw": round(SDS_raw, 3),
        "raw_state": raw_state,
        "confirmed_state": confirm["confirmed"],
        "expand_duration": int(symbol_ts - confirm["expand_start"]) if confirm["expand_start"] else 0,
        "converge_duration": int(symbol_ts - confirm["converge_start"]) if confirm["converge_start"] else 0,
        "volume": volume_combined,
        "volume_bybit": vol_b,
        "volume_binance": vol_bn,
        "bybit_ask": ask_b,
        "binance_bid": bid_bn,
        "spread": spread_exec,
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

    top_state = TOP_STATE.get(symbol)
    if top_state:
        hold_remain = 0
        if top_state.get("displayed") and top_state.get("display_start"):
            hold_remain = max(0, int(TOP_MIN_HOLD_SEC - (symbol_ts - top_state["display_start"])))
        row.update({
            "top_hits": top_state.get("hits"),
            "top_misses": top_state.get("misses"),
            "top_displayed": top_state.get("displayed"),
            "top_hold_remaining": hold_remain,
        })

    return row


async def scan():
    universe = await get_universe()
    if not universe:
        print("[scan] universe empty, skip")
        return

    scan_ts = time.time()
    config = load_config()
    predict_max_pct = float(config.get("predict_max_pct", PREDICT_MAX_PCT))
    diverge_pct = float(config.get("diverge_pct", DIVERGE_PCT))
    diverge_min_sec = float(config.get("diverge_min_sec", DIVERGE_MIN_SEC))
    drawdown_pct = float(config.get("drawdown_pct", DRAWDOWN_PCT))
    converge_hold_sec = float(config.get("converge_hold_sec", CONVERGE_HOLD_SEC))

    sem = asyncio.Semaphore(SCAN_CONCURRENCY)
    tasks = [
        asyncio.create_task(
            scan_symbol(
                symbol,
                predict_max_pct=predict_max_pct,
                diverge_pct=diverge_pct,
                diverge_min_sec=diverge_min_sec,
                drawdown_pct=drawdown_pct,
                converge_hold_sec=converge_hold_sec,
                sem=sem,
            )
        )
        for symbol in universe
    ]
    rows = []
    for coro in asyncio.as_completed(tasks):
        rows.append(await coro)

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

    top_symbols, row_map = update_top_state(rows, candidates, scan_ts)
    top5 = []
    for symbol in top_symbols[:TOP_N]:
        row = row_map.get(symbol)
        if not row:
            continue
        st = TOP_STATE.get(symbol, {})
        if row.get("rank_score") is None and st.get("score_ema") is not None:
            row = dict(row)
            row["rank_score"] = round(st["score_ema"], 6)
        hold_remain = 0
        if st.get("displayed") and st.get("display_start"):
            hold_remain = max(0, int(TOP_MIN_HOLD_SEC - (scan_ts - st["display_start"])))
        row.update({
            "top_hits": st.get("hits"),
            "top_misses": st.get("misses"),
            "top_displayed": st.get("displayed"),
            "top_hold_remaining": hold_remain,
        })
        top5.append(row)

    for idx, r in enumerate(top5, start=1):
        r["rank"] = idx

    os.makedirs("data", exist_ok=True)
    cleanup_states(set(universe))
    atomic_write_json(OUT, rows)

    top5_out = {
        "ts": scan_ts,
        "rows": [
            {
                "rank": r.get("rank"),
                "symbol": r.get("symbol"),
                "bybit_ask": r.get("bybit_ask"),
                "binance_bid": r.get("binance_bid"),
                "spread_pct": r.get("spread_exec_pct"),
                "spread_mid_pct": r.get("spread_mid_pct"),
                "SDS": r.get("SDS"),
                "SDS_raw": r.get("SDS_raw"),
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
    atomic_write_json(TOP5_OUT, top5_out)


async def main():
    print(">>> scan start")
    while True:
        await scan()
        await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(main())
