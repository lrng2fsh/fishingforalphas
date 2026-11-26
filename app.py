import streamlit as st
import pandas as pd
from engine import backtest

st.set_page_config(page_title="FishingForAlphas", layout="wide")
st.title("FishingForAlphas | Research")
st.caption("Reference research engine — cash instruments only; no live execution")
asset = st.selectbox("Instrument class", ["Equity", "Spot crypto"])
symbol = st.text_input("Symbol", "SPY" if asset == "Equity" else "BTC/USD")
upload = st.file_uploader("Historical CSV: date, open, close", type="csv")
window = st.number_input("Moving average window", min_value=2, value=3)
fee = st.number_input("Execution cost (bps per side)", min_value=0., max_value=9999., value=5.)
if upload is None:
    st.info("Synthetic demonstration data — not historical market prices.")
    df = pd.DataFrame({"date": pd.date_range("2025-01-01", periods=60).strftime("%Y-%m-%d"),
                       "open": [100+i*.2+(i%7) for i in range(60)],
                       "close": [100+i*.2+((i+1)%7) for i in range(60)]})
else:
    df = pd.read_csv(upload)
try:
    df["date"] = pd.to_datetime(df["date"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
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
