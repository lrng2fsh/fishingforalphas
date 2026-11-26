"""Streamlit entry point for manual expiration scenarios."""
from datetime import date
from decimal import Decimal
import json

import pandas as pd
import streamlit as st

from exposure_view import render_exposure
from options_lab import ExpirationPayoff, OptionLeg
from option_scenarios import DatedLeg, OptionScenario


def render_options_lab():
    analysis = st.radio("Options analysis", ["Expiration payoff", "Multi-expiry scenario", "Chain exposure"],
                        horizontal=True)
    if analysis == "Chain exposure":
        render_exposure()
    elif analysis == "Multi-expiry scenario":
        _render_scenario()
    else:
        _render_expiration()


def _edit_legs(dated=False):
    columns = {
        "right": pd.Series(dtype="str"),
        "quantity": pd.Series(dtype="Int64"),
        "strike": pd.Series(dtype="float64"),
        "premium": pd.Series(dtype="float64"),
    }
    config = {
        "right": st.column_config.SelectboxColumn("Right", options=["call", "put"], required=True),
        "quantity": st.column_config.NumberColumn("Quantity", step=1, required=True),
        "strike": st.column_config.NumberColumn("Strike", min_value=0.000001, required=True),
        "premium": st.column_config.NumberColumn("Premium", min_value=0., required=True),
    }
    if dated:
        columns.update(expiration=pd.Series(dtype="datetime64[ns]"),
                       iv_pct=pd.Series(dtype="float64"))
        config.update(expiration=st.column_config.DateColumn("Expiration", required=True),
                      iv_pct=st.column_config.NumberColumn("Annual IV (%)", min_value=.01,
                                                          max_value=500., required=True))
    return st.data_editor(pd.DataFrame(columns), num_rows="dynamic", hide_index=True,
                          column_config=config, key="dated_legs" if dated else "expiration_legs")


def _render_expiration():
    symbol = st.text_input("Underlying symbol")
    expiration = st.date_input("Shared expiration", value=None)
    multiplier = st.number_input("Contract multiplier", min_value=1, max_value=1_000_000, value=100)
    fee = st.number_input("Entry fee per contract", min_value=0., value=0.65, step=0.01)
    st.caption("Use a positive quantity to buy and a negative quantity to sell. Enter premium per underlying unit.")
    rows = _edit_legs()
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


def _render_scenario():
    st.caption("Model European options at a chosen date using entered premiums and implied volatilities.")
    symbol = st.text_input("Underlying symbol")
    valuation = st.date_input("Scenario date", value=None)
    spot = st.number_input("Scenario spot", min_value=0., max_value=1e12, value=0.)
    a, b, c = st.columns(3)
    rate = a.number_input("Annual interest rate (%)", min_value=-20., max_value=100., value=0.)
    dividend = b.number_input("Annual dividend yield (%)", min_value=0., max_value=100., value=0.)
    shock = c.number_input("IV shift (percentage points)", min_value=-500., max_value=500., value=0.)
    multiplier = st.number_input("Contract multiplier", min_value=1, max_value=1_000_000, value=100)
    fee = st.number_input("Entry fee per contract", min_value=0., value=.65, step=.01)
    rows = _edit_legs(dated=True)
    if not st.button("Run scenario", type="primary", disabled=rows.empty):
        return
    if rows.isna().to_numpy().any() or not symbol.strip() or valuation is None:
        st.info("Enter the symbol, scenario date, and all leg fields.")
        return
    try:
        if any(quantity != int(quantity) for quantity in rows["quantity"]):
            raise ValueError("Quantities must be whole numbers.")
        legs = tuple(DatedLeg(OptionLeg(right, int(quantity), strike, premium),
                              pd.Timestamp(expiry).date(), iv / 100)
                     for right, quantity, strike, premium, expiry, iv
                     in rows.itertuples(index=False, name=None))
        position = OptionScenario(legs, multiplier=multiplier, fee_per_contract=fee)
        assumptions = {"rate": rate / 100, "dividend_yield": dividend / 100,
                       "volatility_shift": shock / 100}
        central = position.evaluate(valuation, spot, **assumptions)
        prices = sorted({min(10**12, max(.000001, spot * (0.8 + step / 100))) for step in range(41)})
        curve = [{"Spot": price, "Model P/L": position.evaluate(valuation, price, **assumptions)["pnl"]}
                 for price in prices]
    except (ValueError, OverflowError) as exc:
        st.error(str(exc))
        return
    a, b, c = st.columns(3)
    a.metric("Model P/L", f'{central["pnl"]:,.2f}')
    b.metric("Position value", f'{central["mark"]:,.2f}')
    c.metric("Entry cash flow", f'{central["entry_cash_flow"]:,.2f}')
    st.line_chart(pd.DataFrame(curve), x="Spot", y="Model P/L")
    if valuation < position.first_expiration:
        labels = ("Delta", "Gamma", "Theta per day", "Vega per IV point")
        for column, label, value in zip(st.columns(4), labels, central["greeks"].values()):
            column.metric(label, f"{value:,.4f}")
    else:
        st.caption("Position Greeks are unavailable at the first expiration.")
    report = {"model": "black-scholes-act365-v1", "symbol": symbol.strip(),
              "multiplier": multiplier, "fee_per_contract": fee,
              "legs": [{**vars(item.leg), "expiration": item.expiration.isoformat(),
                        "annual_volatility": item.volatility} for item in legs],
              **central, "curve": curve}
    st.download_button("Download scenario", json.dumps(report, default=str, indent=2, allow_nan=False),
                       "option-scenario.json", "application/json", on_click="ignore")
