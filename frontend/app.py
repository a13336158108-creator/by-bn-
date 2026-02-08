import json
import time
from pathlib import Path

import pandas as pd
import streamlit as st

DATA = (Path(__file__).resolve().parent / ".." / "data" / "snapshot.json").resolve()
TOP5 = (Path(__file__).resolve().parent / ".." / "data" / "top5.json").resolve()
CONFIG_PATH = (Path(__file__).resolve().parent / ".." / "data" / "config.json").resolve()

DEFAULT_CONFIG = {
    "predict_max_pct": 0.01,
    "diverge_pct": 0.03,
    "diverge_min_sec": 5,
    "drawdown_pct": 0.015,
    "converge_hold_sec": 5,
}

STAGE_LABELS = {
    "PREDICT": "\u9884\u6d4b\u533a",
    "EXPANDING": "\u6269\u6563\u4e2d",
    "DIVERGED": "\u5df2\u6269\u6563",
    "CONVERGING": "\u5f52\u62e2\u4e2d",
    "CONVERGE_CONFIRMED": "\u5f52\u62e2\u786e\u8ba4",
    "DIVERGE_PENDING": "\u6269\u6563\u5f85\u786e\u8ba4",
    "NEGATIVE": "\u8d1f\u6ea2\u4ef7",
    "NEUTRAL": "\u4e2d\u6027",
}

DIVERGE_HINT_LABELS = {
    "EXPAND_MOMENTUM": "\u6269\u6563\u4ecd\u6709\u52a8\u80fd\uff0c\u53ef\u80fd\u7ee7\u7eed\u6269\u5927",
    "CONVERGE_WARNING": "\u6269\u6563\u52a8\u80fd\u8870\u51cf\uff0c\u8b66\u60d5\u5f00\u59cb\u5f52\u62e2",
}

CONVERGE_LABELS = {
    "CONVERGE_CONFIRMED": "\u5f52\u62e2\u786e\u8ba4",
}

DISPLAY_COLS = {
    "symbol": "\u4ea4\u6613\u5bf9",
    "status": "\u72b6\u6001",
    "bybit_ask": "Bybit \u5356\u4e00",
    "binance_bid": "Binance \u4e70\u4e00",
    "spread_exec_pct": "\u53ef\u6210\u4ea4\u4ef7\u5dee(%)",
    "spread_mid_pct": "\u4e2d\u4ef7\u4ef7\u5dee(%)",
    "spread_delta_pct": "\u4ef7\u5dee\u53d8\u5316(%)",
    "SDS": "SDS",
    "SDS_raw": "SDS(\u539f\u59cb)",
    "raw_state": "\u539f\u59cb\u72b6\u6001",
    "confirmed_state": "\u786e\u8ba4\u72b6\u6001",
    "stage_label": "\u9636\u6bb5",
    "rank_score": "\u6392\u540d\u5206\u6570",
    "rank_components": "\u8bc4\u5206\u6784\u6210",
    "top_displayed": "Top5\u7a33\u5b9a\u663e\u793a",
    "top_hits": "\u8fde\u7eed\u547d\u4e2d\u6570",
    "top_misses": "\u8fde\u7eed\u672a\u547d\u4e2d\u6570",
    "top_hold_remaining": "\u5c55\u793a\u5269\u4f59(\u79d2)",
    "diverged": "\u5df2\u6269\u6563",
    "max_spread_pct": "\u6700\u5927\u4ef7\u5dee(%)",
    "diverge_hint_label": "\u6269\u6563\u52a8\u80fd",
    "converge_signal_label": "\u5f52\u62e2\u4fe1\u53f7",
    "expand_duration": "\u6269\u6563\u6301\u7eed(\u79d2)",
    "converge_duration": "\u5f52\u62e2\u6301\u7eed(\u79d2)",
    "volume": "24h\u6210\u4ea4\u989d(\u8f83\u5c0f\u503c)",
    "volume_bybit": "Bybit 24h\u6210\u4ea4\u989d",
    "volume_binance": "Binance 24h\u6210\u4ea4\u989d",
}


def load_json(path, default):
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def format_ts(ts_value):
    if ts_value is None:
        return "N/A"
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts_value)))
    except Exception:
        return "N/A"


def load_config(path):
    cfg = dict(DEFAULT_CONFIG)
    data = load_json(path, {})
    if isinstance(data, dict):
        for key in cfg:
            if isinstance(data.get(key), (int, float)):
                cfg[key] = data[key]
    return cfg


def save_config(path, cfg):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def get_status(row):
    confirmed = row.get("confirmed_state")
    if pd.notna(confirmed) and confirmed:
        return confirmed
    return row.get("raw_state")


def build_rank_components(df):
    if "rank_components" in df.columns and df["rank_components"].notna().any():
        return df
    needed = {"rank_sds", "rank_liq", "rank_book"}
    if not needed.issubset(df.columns):
        df["rank_components"] = pd.NA
        return df

    def fmt_row(r):
        if pd.isna(r.get("rank_sds")) or pd.isna(r.get("rank_liq")) or pd.isna(r.get("rank_book")):
            return pd.NA
        return f"sds={r['rank_sds']},liq={r['rank_liq']},book={r['rank_book']}"

    df["rank_components"] = df.apply(fmt_row, axis=1)
    return df


st.set_page_config(layout="wide")
st.title("\u8de8\u6240\u4ef7\u5dee\u76d1\u63a7\uff08Bybit vs Binance\uff09")

config = load_config(CONFIG_PATH)
st.sidebar.header("\u7b56\u7565\u53c2\u6570")
predict_max_pct = st.sidebar.number_input(
    "\u9884\u6d4b\u533a\u4e0a\u9650(%)",
    value=float(config["predict_max_pct"]) * 100,
    min_value=0.0,
    step=0.1,
)
st.sidebar.caption("\u4ef7\u5dee\u2264\u6b64\u503c\u65f6\u8fdb\u5165\u201c\u9884\u6d4b\u533a\u201d\uff08\u5355\u4f4d\uff1a%)")
diverge_pct = st.sidebar.number_input(
    "\u6269\u6563\u76ee\u6807(%)",
    value=float(config["diverge_pct"]) * 100,
    min_value=0.0,
    step=0.1,
)
st.sidebar.caption("\u4ef7\u5dee\u7a33\u5b9a\u8d85\u8fc7\u6b64\u503c\u65f6\u53ef\u8bb0\u4e3a\u201c\u5df2\u6269\u6563\u201d\uff08\u5355\u4f4d\uff1a%))")
diverge_min_sec = st.sidebar.number_input(
    "\u6269\u6563\u6301\u7eed\u79d2\u6570",
    value=int(config["diverge_min_sec"]),
    min_value=0,
    step=1,
)
st.sidebar.caption("\u4ef7\u5dee\u8d85\u8fc7\u6269\u6563\u76ee\u6807\u9700\u8fde\u7eed\u6ee1\u8db3\u7684\u65f6\u95f4\uff08\u5355\u4f4d\uff1a\u79d2\uff09")
drawdown_pct = st.sidebar.number_input(
    "\u56de\u64a4\u9608\u503c(%)",
    value=float(config["drawdown_pct"]) * 100,
    min_value=0.0,
    step=0.1,
)
st.sidebar.caption("\u5df2\u6269\u6563\u540e\uff0c\u4ece\u6700\u5927\u4ef7\u5dee\u56de\u843d\u8d85\u8fc7\u6b64\u6bd4\u4f8b\u65f6\u8ba4\u4e3a\u5f00\u59cb\u5f52\u62e2\uff08\u5355\u4f4d\uff1a%))")
converge_hold_sec = st.sidebar.number_input(
    "\u5f52\u62e2\u6761\u4ef6\u6301\u7eed\u79d2\u6570",
    value=int(config["converge_hold_sec"]),
    min_value=0,
    step=1,
)
st.sidebar.caption("\u5f52\u62e2\u6761\u4ef6\u9700\u6301\u7eed\u6ee1\u8db3\u7684\u65f6\u95f4\uff08\u5355\u4f4d\uff1a\u79d2\uff09")

new_config = {
    "predict_max_pct": predict_max_pct / 100,
    "diverge_pct": diverge_pct / 100,
    "diverge_min_sec": int(diverge_min_sec),
    "drawdown_pct": drawdown_pct / 100,
    "converge_hold_sec": int(converge_hold_sec),
}
if new_config != config:
    save_config(CONFIG_PATH, new_config)
    st.sidebar.caption("\u914d\u7f6e\u5df2\u5199\u5165 data/config.json")

rows = load_json(DATA, [])
if not rows:
    st.warning("\u6682\u65e0\u6570\u636e\uff0c\u8bf7\u786e\u8ba4 scanner.py \u6b63\u5728\u8fd0\u884c\u3002")
    st.stop()

df = pd.DataFrame(rows)
top5_data = load_json(TOP5, {})
df_top5 = pd.DataFrame(top5_data.get("rows", [])) if top5_data else pd.DataFrame()
last_ts = top5_data.get("ts") if isinstance(top5_data, dict) else None
if last_ts is None:
    try:
        last_ts = DATA.stat().st_mtime
    except Exception:
        last_ts = None
st.caption(f"\u6700\u540e\u66f4\u65b0\u65f6\u95f4: {format_ts(last_ts)}")

for col in [
    "bybit_ask",
    "binance_bid",
    "spread_exec_pct",
    "spread_mid_pct",
    "spread_delta_pct",
    "SDS",
    "SDS_raw",
    "rank_score",
    "rank_sds",
    "rank_liq",
    "rank_book",
    "top_hits",
    "top_misses",
    "top_displayed",
    "top_hold_remaining",
    "max_spread_pct",
    "expand_duration",
    "converge_duration",
    "volume",
    "volume_bybit",
    "volume_binance",
]:
    if col not in df.columns:
        df[col] = pd.NA

df["status"] = df.apply(get_status, axis=1)
empty_stage = pd.Series(index=df.index, dtype=object)
df["stage_label"] = df.get("stage", empty_stage).map(STAGE_LABELS).fillna(df.get("stage"))
df["diverge_hint_label"] = df.get("diverge_hint", empty_stage).map(DIVERGE_HINT_LABELS).fillna(df.get("diverge_hint"))
df["converge_signal_label"] = df.get("converge_signal", empty_stage).map(CONVERGE_LABELS).fillna(df.get("converge_signal"))

df = build_rank_components(df)
df_top5 = build_rank_components(df_top5)

for col in [
    "bybit_ask",
    "binance_bid",
    "spread_exec_pct",
    "spread_mid_pct",
    "spread_delta_pct",
    "SDS",
    "SDS_raw",
    "rank_score",
    "rank_sds",
    "rank_liq",
    "rank_book",
    "top_hits",
    "top_misses",
    "top_displayed",
    "top_hold_remaining",
    "max_spread_pct",
    "expand_duration",
    "converge_duration",
    "volume",
    "volume_bybit",
    "volume_binance",
]:
    df[col] = pd.to_numeric(df[col], errors="coerce")
if not df_top5.empty:
    for col in ["bybit_ask", "binance_bid", "spread_pct", "spread_exec_pct", "spread_mid_pct", "SDS", "SDS_raw", "rank_score", "top_hits", "top_misses", "top_hold_remaining"]:
        if col in df_top5.columns:
            df_top5[col] = pd.to_numeric(df_top5[col], errors="coerce")

sort_options = {
    "\u4ef7\u5dee\u53d8\u5316(%)": "spread_delta_pct",
    "\u53ef\u6210\u4ea4\u4ef7\u5dee(%)": "spread_exec_pct",
    "\u4e2d\u4ef7\u4ef7\u5dee(%)": "spread_mid_pct",
    "SDS": "SDS",
    "\u6392\u540d\u5206\u6570": "rank_score",
}
sort_label = st.sidebar.selectbox("\u6392\u5e8f\u5b57\u6bb5", list(sort_options.keys()), index=0)
sort_field = sort_options[sort_label]
sort_desc = st.sidebar.checkbox("\u964d\u5e8f\u6392\u5e8f", True)
df = df.sort_values(by=sort_field, ascending=not sort_desc)

monitor_tab, stats_tab = st.tabs(["\u76d1\u63a7", "\u7edf\u8ba1"])

with monitor_tab:
    st.subheader("\u9884\u6d4b\u533a Top5")
    if not df_top5.empty:
        df_top5_view = df_top5.copy()
        if "spread_pct" in df_top5_view.columns:
            df_top5_view = df_top5_view.rename(columns={"spread_pct": "spread_exec_pct"})
        top5_cols = [
            "rank",
            "symbol",
            "bybit_ask",
            "binance_bid",
            "spread_exec_pct",
            "spread_mid_pct",
            "SDS",
            "SDS_raw",
            "raw_state",
            "confirmed_state",
            "rank_score",
            "rank_components",
            "top_displayed",
            "top_hits",
            "top_misses",
            "top_hold_remaining",
        ]
        st.dataframe(
            df_top5_view.reindex(columns=top5_cols).rename(columns=DISPLAY_COLS),
            use_container_width=True,
        )
    else:
        st.write("\u6682\u65e0 Top5 \u6570\u636e\u3002")

    st.subheader("\u5df2\u6269\u6563\u72b6\u6001")
    if "diverged" in df.columns:
        df_diverged = df[df["diverged"] == True].copy()
    else:
        df_diverged = df.iloc[0:0].copy()
    if not df_diverged.empty:
        diverged_cols = [
            "symbol",
            "spread_exec_pct",
            "spread_mid_pct",
            "SDS",
            "SDS_raw",
            "max_spread_pct",
            "raw_state",
            "confirmed_state",
            "diverge_hint_label",
        ]
        st.dataframe(
            df_diverged.reindex(columns=diverged_cols).rename(columns=DISPLAY_COLS),
            use_container_width=True,
        )
    else:
        st.write("\u6682\u65e0\u5df2\u6269\u6563\u5e01\u5bf9\u3002")

    st.subheader("\u5f52\u62e2\u786e\u8ba4")
    if "converge_signal" in df.columns:
        df_converge = df[df["converge_signal"].notna()].copy()
    else:
        df_converge = df.iloc[0:0].copy()
    if not df_converge.empty:
        converge_cols = [
            "symbol",
            "spread_exec_pct",
            "spread_mid_pct",
            "SDS",
            "SDS_raw",
            "max_spread_pct",
            "confirmed_state",
            "converge_signal_label",
        ]
        st.dataframe(
            df_converge.reindex(columns=converge_cols).rename(columns=DISPLAY_COLS),
            use_container_width=True,
        )
    else:
        st.write("\u6682\u65e0\u5f52\u62e2\u786e\u8ba4\u4fe1\u53f7\u3002")

    st.subheader("\u5168\u91cf\u7ed3\u6784\u8868")
    st.dataframe(
        df.reindex(
            columns=[
                "symbol",
                "status",
                "bybit_ask",
                "binance_bid",
                "spread_exec_pct",
                "spread_mid_pct",
                "spread_delta_pct",
                "SDS",
                "SDS_raw",
                "raw_state",
                "confirmed_state",
                "stage_label",
                "rank_score",
                "rank_components",
                "top_displayed",
                "top_hits",
                "top_misses",
                "top_hold_remaining",
                "diverged",
                "max_spread_pct",
                "diverge_hint_label",
                "converge_signal_label",
                "expand_duration",
                "converge_duration",
                "volume",
                "volume_bybit",
                "volume_binance",
            ]
        ).rename(columns=DISPLAY_COLS),
        use_container_width=True,
        height=520,
    )

    st.subheader("\u5019\u9009\u6c60")
    df_candidates = df[
        (df.get("stage") == "PREDICT")
        & (df.get("SDS") > 0)
        & ((df.get("raw_state") == "EXPAND") | (df.get("confirmed_state") == "EXPAND_CONFIRMED"))
    ].copy()
    if not df_candidates.empty:
        candidate_cols = [
            "symbol",
            "spread_exec_pct",
            "spread_mid_pct",
            "SDS",
            "SDS_raw",
            "raw_state",
            "confirmed_state",
            "rank_score",
            "rank_components",
            "top_displayed",
            "top_hits",
            "top_misses",
            "top_hold_remaining",
        ]
        st.dataframe(
            df_candidates.reindex(columns=candidate_cols).rename(columns=DISPLAY_COLS),
            use_container_width=True,
        )
    else:
        st.write("\u6682\u65e0\u5019\u9009\u5e01\u5bf9\u3002")

with stats_tab:
    st.subheader("\u9636\u6bb5\u7edf\u8ba1")
    total_symbols = int(len(df))
    if "stage" in df.columns:
        predict_count = int((df["stage"] == "PREDICT").sum())
        expanding_count = int((df["stage"] == "EXPANDING").sum())
        diverged_count = int((df["stage"] == "DIVERGED").sum())
        converging_count = int((df["stage"] == "CONVERGING").sum())
        converge_count = int((df["stage"] == "CONVERGE_CONFIRMED").sum())
    else:
        predict_count = expanding_count = diverged_count = converging_count = converge_count = 0

    col1, col2, col3, col4, col5, col6 = st.columns(6)
    col1.metric("\u603b\u6570", str(total_symbols))
    col2.metric("\u9884\u6d4b\u533a", str(predict_count))
    col3.metric("\u6269\u6563\u4e2d", str(expanding_count))
    col4.metric("\u5df2\u6269\u6563", str(diverged_count))
    col5.metric("\u5f52\u62e2\u4e2d", str(converging_count))
    col6.metric("\u5f52\u62e2\u786e\u8ba4", str(converge_count))

    stage_counts = df["stage_label"].value_counts(dropna=False).reset_index()
    stage_counts.columns = ["\u9636\u6bb5", "\u6570\u91cf"]
    st.dataframe(stage_counts, use_container_width=True)

st.caption("\u6bcf10\u79d2\u81ea\u52a8\u5237\u65b0")
time.sleep(10)
st.rerun()
