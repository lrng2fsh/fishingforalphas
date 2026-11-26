"""Streamlit entry point for uploaded pre-earnings IV studies."""
import json

import pandas as pd
import streamlit as st

from earnings_research import run_study


def render_earnings_study():
    events = st.file_uploader("Point-in-time earnings schedules CSV", type="csv")
    iv = st.file_uploader("Implied volatility snapshots CSV", type="csv")
    sessions = st.file_uploader("Exchange sessions CSV", type="csv", key="earnings_sessions")
    event_source = st.text_input("Earnings source and version")
    iv_source = st.text_input("IV source and version")
    series = st.text_input("IV series definition", placeholder="30-day constant-maturity ATM IV")
    a, b, c = st.columns(3)
    entry = a.number_input("Entry sessions before event", min_value=2, max_value=252, value=10)
    exit_offset = b.number_input("Exit sessions before event", min_value=1, max_value=251, value=1)
    age = c.number_input("Maximum snapshot age (minutes)", min_value=0, max_value=1440, value=30)
    if not st.button("Run earnings study", type="primary",
                     disabled=any(upload is None for upload in (events, iv, sessions))):
        return
    try:
        report = run_study(events.getvalue(), iv.getvalue(), sessions.getvalue(),
                           event_source=event_source, iv_source=iv_source, iv_series=series,
                           entry_sessions=entry, exit_sessions=exit_offset,
                           max_snapshot_age_minutes=age)
    except (ValueError, OverflowError) as exc:
        st.error(str(exc))
        return
    a, b, c = st.columns(3)
    a.metric("Events measured", report["coverage"].get("measured", 0))
    median = report["median_iv_change_points"]
    b.metric("Median IV change (points)", f"{median:+.2f}" if median is not None else "Unavailable")
    fraction = report["fraction_iv_increased"]
    c.metric("Events with IV increases", f"{fraction:.1%}" if fraction is not None else "Unavailable")
    st.dataframe(pd.DataFrame(report["observations"]))
    st.download_button("Download earnings study", json.dumps(report, indent=2, allow_nan=False),
                       "earnings-iv-study.json", "application/json", on_click="ignore")
