# Research foundation

Run with Python 3.12: pip install -r requirements.txt; streamlit run app.py.
Tests: python -m unittest -v.

This vertical slice supports CSV-based equity and spot crypto research. Futures and options require instrument-specific contract multipliers, margin, expiry, settlement and execution models before backtesting. Do not use the reference engine for them.

Next: evaluate LEAN for event-driven multi-asset execution, VectorBT for vectorized research, QuantLib for derivatives, CCXT for crypto, Kronos for forecasting, and Vibe Trading for AI research. Check licenses and validate integration against fixtures before adoption. Build provider adapters, point-in-time datasets, strategy specifications and walk-forward evaluation. AI-generated strategies must be validated before paper trading; live trading remains disabled.

## Chronological holdout

The cutoff is inclusive on the holdout side. Rank candidate windows by training marked-to-market
return and break ties toward the shorter window. A prior close above its trailing moving average
targets a long position at the next bar's open. Holdout starts from fresh cash, with prior closes
available for indicator warmup. The JSON report records the input SHA-256, cutoff, candidate scores,
selected window, cost assumptions, and holdout trades and equity.

Assumptions include one instrument, fractional units, full allocation, per-side proportional fees,
and marking open positions at the final close. Corporate actions, independent slippage, spreads,
liquidity, financing, market calendars, and missing bar detection are pending. Use consistent
price adjustment on both open and close. A single-symbol CSV cannot establish a point-in-time
universe or demonstrate survivorship controls. Repeated holdout inspection turns that period into
development data. Use a separate untouched period before making performance claims.
