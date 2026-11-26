"""Streamlit entry point for manual expiration scenarios."""
from datetime import date
from decimal import Decimal
import json

import pandas as pd
import streamlit as st

from options_lab import ExpirationPayoff, OptionLeg


def render_options_lab():
    symbol = st.text_input("Underlying symbol")
    expiration = st.date_input("Shared expiration", value=None)
    multiplier = st.number_input("Contract multiplier", min_value=1, max_value=1_000_000, value=100)
    fee = st.number_input("Entry fee per contract", min_value=0., value=0.65, step=0.01)
    st.caption("Use a positive quantity to buy and a negative quantity to sell. Enter premium per underlying unit.")
    rows = st.data_editor(
        pd.DataFrame({
            "right": pd.Series(dtype="str"),
            "quantity": pd.Series(dtype="Int64"),
            "strike": pd.Series(dtype="float64"),
            "premium": pd.Series(dtype="float64"),
        }),
        num_rows="dynamic",
        hide_index=True,
        column_config={
            "right": st.column_config.SelectboxColumn("Right", options=["call", "put"], required=True),
            "quantity": st.column_config.NumberColumn("Quantity", step=1, required=True),
            "strike": st.column_config.NumberColumn("Strike", min_value=0.000001, required=True),
            "premium": st.column_config.NumberColumn("Premium", min_value=0., required=True),
        },
    )
    if rows.empty:
        st.info("Add option legs to see expiration P/L.")
        return
    if rows.isna().to_numpy().any() or not symbol.strip() or not isinstance(expiration, date):
        st.info("Enter the symbol, expiration, and all leg fields.")
        return
    if any(quantity != int(quantity) for quantity in rows["quantity"]):
        st.error("Quantities must be whole numbers.")
        return
    try:
        legs = tuple(OptionLeg(right, int(quantity), strike, premium)
                     for right, quantity, strike, premium in rows.itertuples(index=False, name=None))
        position = ExpirationPayoff(legs, multiplier, fee)
        summary = position.summarize()
    except ValueError as exc:
        st.error(str(exc))
        return

    def money(value):
        return "Unbounded" if value is None else f"{value:,.2f}"

    a, b, c = st.columns(3)
    a.metric("Entry cash flow", money(summary["entry_cash_flow"]))
    b.metric("Maximum P/L", money(summary["maximum_pnl"]))
    c.metric("Minimum P/L", money(summary["minimum_pnl"]))

    prices = {price for price, _ in summary["payoff_vertices"]}
    prices.update(summary["breakeven_prices"])
    last_price = max(prices) * Decimal("1.2")
    prices.add(last_price)
    chart = pd.DataFrame({
        "Expiration price": [float(price) for price in sorted(prices)],
        "Position P/L": [float(position.pnl_at(price)) for price in sorted(prices)],
    })
    st.line_chart(chart, x="Expiration price", y="Position P/L")
    breakevens = ", ".join(f"{price:,.6f}".rstrip("0").rstrip(".")
                           for price in summary["breakeven_prices"])
    if breakevens:
        st.markdown(f"**Breakeven prices** {breakevens}")
    for start, end in summary["zero_pnl_intervals"]:
        if end is None:
            st.markdown(f"**Zero P/L** at prices of {start:,} and above")
        else:
            st.markdown(f"**Zero P/L** from {start:,} through {end:,}")
    st.caption("The chart shows expiration P/L in the instrument’s quote currency after entry fees.")

    report = {
        "symbol": symbol.strip(),
        "expiration": expiration.isoformat(),
        "multiplier": multiplier,
        "fee_per_contract": position.fee_per_contract,
        "legs": [vars(leg) for leg in legs],
        **summary,
    }
    st.download_button("Download payoff report", json.dumps(report, default=str, indent=2),
                       "expiration-payoff.json", "application/json", on_click="ignore")
