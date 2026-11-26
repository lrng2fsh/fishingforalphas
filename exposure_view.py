"""Streamlit entry point for point-in-time options chain exposure."""
import json

import pandas as pd
import streamlit as st

from exposure_research import run_exposure


def render_exposure():
    chain = st.file_uploader("Option chain publications CSV", type="csv")
    a, b = st.columns(2)
    symbol = a.text_input("Underlying symbol")
    source = b.text_input("Chain source and version")
    a, b, c = st.columns(3)
    as_of = a.text_input("Snapshot timestamp with UTC offset")
    spot = b.number_input("Spot at snapshot", min_value=0., max_value=1e12, value=0.)
    expiry = c.text_input("Latest expiration timestamp (optional)")
    positioning = st.selectbox("Assumed dealer positioning",
                               ["calls-long-puts-short", "calls-short-puts-long"], index=None)
    use_threshold = st.checkbox("Compare centroid gap to a threshold")
    threshold = (st.number_input("Centroid gap threshold", min_value=0., value=3.)
                 if use_threshold else None)
    if not st.button("Calculate exposures", type="primary", disabled=chain is None or not positioning):
        return
    try:
        report = run_exposure(chain.getvalue(), underlying=symbol, source=source, as_of=as_of,
                              spot=spot, positioning=positioning, expiry_limit=expiry,
                              convergence_threshold=threshold)
    except (ValueError, OverflowError) as exc:
        st.error(str(exc))
        return
    a, b, c = st.columns(3)
    call, put = report["oi_centroids"]["call"], report["oi_centroids"]["put"]
    gap = report["centroid_gap"]
    a.metric("Call OI centroid", f"{call:,.2f}" if call is not None else "Unavailable")
    b.metric("Put OI centroid", f"{put:,.2f}" if put is not None else "Unavailable")
    c.metric("Centroid gap", f"{gap:,.2f}" if gap is not None else "Unavailable")
    outcome = report["within_convergence_threshold"]
    if outcome is not None:
        st.caption("Gap is within the chosen threshold." if outcome else "Gap exceeds the chosen threshold.")
    frame = pd.DataFrame(report["strike_exposures"])
    st.bar_chart(frame.rename(columns={"gamma_dollars_per_1pct_spot": "Gamma exposure per 1% spot"}),
                 x="strike", y="Gamma exposure per 1% spot")
    st.dataframe(frame)
    st.download_button("Download exposure report", json.dumps(report, indent=2, allow_nan=False),
                       "chain-exposure.json", "application/json", on_click="ignore")
