import json

import streamlit as st
import pandas as pd
from earnings_view import render_earnings_study
from engine import backtest
from market_data import AssetClass, Instrument
from options_view import render_options_lab
from orb import run_orb
from research import load_csv, run_study

st.set_page_config(page_title="FishingForAlphas", layout="wide")
st.title("FishingForAlphas | Research")
workspace = st.radio("Workspace", ["Strategy research", "Options lab", "Earnings research"], horizontal=True)
if workspace == "Options lab":
    render_options_lab()
    st.stop()
if workspace == "Earnings research":
    render_earnings_study()
    st.stop()
st.caption("Cash instrument strategy research")
asset = st.selectbox("Instrument class", ["Equity", "Spot crypto"])
symbol = st.text_input("Symbol", "SPY" if asset == "Equity" else "BTC/USD")
fee = st.number_input("Execution cost (bps per side)", min_value=0., max_value=9999., value=5.)
mode = st.radio("Evaluation", ["Holdout study", "Reference backtest", "ORB replay"], horizontal=True)
if mode == "ORB replay":
    if asset != "Equity":
        st.info("Select Equity to run ORB replay.")
        st.stop()
    published = st.file_uploader("Published OHLC bars CSV", type="csv")
    sessions = st.file_uploader("Exchange sessions CSV", type="csv")
    source = st.text_input("Data source and version")
    interval = st.number_input("Bar interval (minutes)", min_value=1, value=5)
    opening_range = st.number_input("Opening range (minutes)", min_value=1, value=15)
    if st.button("Run ORB replay", type="primary", disabled=published is None or sessions is None):
        try:
            report = run_orb(published.getvalue(), sessions.getvalue(), symbol=symbol, source=source,
                             interval_minutes=interval, range_minutes=opening_range, fee_bps=fee)
            result_json = json.dumps(report, indent=2, allow_nan=False)
            a, b, c = st.columns(3)
            a.metric("Return", f'{report["return"]:.2%}')
            b.metric("Session-end drawdown", f'{report["session_end_max_drawdown"]:.2%}')
            c.metric("Completed trades", len(report["trades"]))
            st.line_chart(pd.DataFrame(report["session_end_equity"]).set_index("session_close"))
            if report["trades"]:
                st.dataframe(pd.DataFrame(report["trades"]))
            st.download_button("Download ORB report", result_json, "orb-replay.json",
                               "application/json", on_click="ignore")
        except (ValueError, OverflowError) as exc:
            st.error(str(exc))
    st.stop()

upload = st.file_uploader("Historical CSV: date, open, close", type="csv")
if mode == "Holdout study":
    cutoff = st.text_input("Holdout start (ISO date or timestamp with offset)")
    candidates = st.text_input("Candidate moving average windows", "5, 10, 20")
    if upload is None:
        st.info("Upload a historical CSV to run a holdout study.")
    elif st.button("Run study", type="primary"):
        try:
            instrument = Instrument(symbol, AssetClass.EQUITY if asset == "Equity" else AssetClass.CRYPTO)
            windows = [int(window.strip()) for window in candidates.split(",")]
            study = run_study(upload.getvalue(), instrument, cutoff, windows, fee_bps=fee)
            holdout = study["holdout"]
            st.subheader(f"{symbol} holdout")
            a, b, c = st.columns(3)
            a.metric("Selected window", study["selected_window"])
            b.metric("Holdout return", f'{holdout["return"]:.2%}')
            c.metric("Holdout drawdown", f'{holdout["max_drawdown"]:.2%}')
            st.caption(f'{study["training_bar_count"]} training bars and {study["holdout_bar_count"]} holdout bars. '
                       'The holdout starts with cash. Returns include modeled per-side fees and open positions are marked at the close.')
            st.line_chart(pd.DataFrame(holdout["equity"]).set_index("date"))
            st.dataframe(pd.DataFrame(study["training_scores"]))
            st.download_button("Download study JSON", json.dumps(study, indent=2, allow_nan=False),
                               "holdout-study.json", "application/json", on_click="ignore")
        except (ValueError, OverflowError) as exc:
            st.error(str(exc))
    st.stop()

window = st.number_input("Moving average window", min_value=2, value=3)
if upload is None:
    st.info("Synthetic demonstration data — not historical market prices.")
    df = pd.DataFrame({"date": pd.date_range("2025-01-01", periods=60).strftime("%Y-%m-%d"),
                       "open": [100+i*.2+(i%7) for i in range(60)],
                       "close": [100+i*.2+((i+1)%7) for i in range(60)]})
else:
    try:
        df = pd.DataFrame({"date": bar.timestamp, "open": bar.open, "close": bar.close}
                          for bar in load_csv(upload.getvalue()))
    except (ValueError, OverflowError) as exc:
        st.error(str(exc))
        st.stop()
try:
    df["date"] = pd.to_datetime(df["date"], utc=True).map(lambda timestamp: timestamp.isoformat(timespec="microseconds"))
    for col in ["open", "close"]:
        df[col] = pd.to_numeric(df[col])
    result = backtest(df.to_dict("records"), int(window), fee_bps=fee)
    st.subheader(symbol)
    st.line_chart(df.set_index("date")["close"])
    a,b = st.columns(2)
    a.metric("Marked-to-market return", f'{result["return"]:.2%}')
    b.metric("Maximum drawdown", f'{result["max_drawdown"]:.2%}')
    st.line_chart(pd.DataFrame(result["equity"]).set_index("date"))
    st.dataframe(pd.DataFrame(result["trades"], columns=["date","side","price"]))
    st.caption("Fractional units; no leverage, dividends, funding, taxes or final liquidation fee. Costs are a simplified per-side assumption.")
except (ValueError, KeyError, TypeError) as exc:
    st.error(str(exc))
