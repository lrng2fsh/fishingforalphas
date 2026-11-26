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

## Opening range breakout replay

Supply a single equity's unadjusted, regular-session OHLC bars at the chosen interval, plus a
session schedule from that exchange or provider. Use the same coverage period for both inputs.

- Bars CSV columns are `opens_at,closes_at,available_at,open,high,low,close`. Use ISO timestamps
  with UTC offsets. `available_at` records when the completed bar or its revision became known.
  Preserve original publication times and values when the source provides them. A final
  revised-only history cannot reproduce point-in-time signals.
- Sessions CSV columns are `opens_at,closes_at`. List sessions in chronological order, including
  early closes. Omit holidays. Use the applicable offset on each date. The replay requires every
  scheduled bar and rejects gaps, misaligned bars, and out-of-session records.
- The replay takes the high of the first N minutes and requires a later completed bar to close
  above it. It uses first-publication values throughout. The next open qualifies only when both
  the full opening range and the signal are available by that instant. Equal timestamps assume
  zero processing delay. Signals with missed next-open fills expire.
- Each session allows at most one long position with fractional sizing. Exit uses the open of
  the last scheduled bar, one interval before the close. Both fills use first-reported bar opens
  as historical execution proxies and apply proportional fees. Reported drawdown uses the
  session-end cash curve. Quotes, spread, slippage, market impact, and intraday drawdown are
  outside this model.

The report identifies both inputs by SHA-256. Supply the provider and dataset version through
`--source`. The ingestion class also exposes as-of snapshots using the latest revision published
by a requested timestamp. The optional XNYS exporter uses the pinned `exchange-calendars` release.
Compare its schedule with exchange notices for ad hoc interruptions and use the appropriate
calendar for the dataset. Historical provider transport remains pending.

## Options expiration payoff

The manual options lab is for European-style expiration scenarios on underlyings with
nonnegative prices and one common contract multiplier. A signed contract quantity determines
premium and intrinsic cash flows. Entry fees apply to each contract. The payoff uses its
piecewise linear shape to find extrema and breakevens across the entire price domain, including
the high-price tail. JSON decimals are serialized as strings.

Use this view for single-expiry structures such as verticals, butterflies and iron condors.
It excludes early exercise and assignment, exercise fees, margin, stock legs, contract-specific
deliverables and intraday valuation. Ratio diagonals and earnings volatility require
multi-expiry pricing, point-in-time quotes and volatility scenarios.

## Multi-expiry scenarios

The multi-expiry mode uses QuantLib's Black calculator for European options with a flat
continuously compounded interest rate, continuous dividend yield, and Actual/365 time.
Supply the entry premium and annual IV per leg. The IV shift is in absolute percentage
points. Model P/L combines the signed position value with entry cash flow after fees.
Delta is per unit of spot, gamma is the change in delta per unit of spot, theta is per
calendar day, and vega is per one percentage point of annual IV.

At the first expiration, that day's legs settle at intrinsic value while later legs retain
time value. Position Greeks are omitted at that boundary. Scenarios after the first expiry
require a settlement path and are outside this workflow. The chart samples a spot range
around the entered scenario price. The report records the leg inputs, model assumptions,
central valuation, and sampled curve. This is a manual model, with no quote calibration,
volatility surface, exercise modeling, or earnings performance evidence.
