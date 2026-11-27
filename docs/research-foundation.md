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

## Pre-earnings implied volatility

Supply historical scheduled announcement versions and IV snapshots with original availability
timestamps. Reconstructing prior announcement dates from today's calendar would introduce
look-ahead. Use these CSV columns:

- Events use `event_id,symbol,announces_at,available_at`. Keep the same event ID across all
  revisions. A blank `announces_at` marks a cancellation. Provide the actual scheduled time
  known at that moment, including offsets. Do not substitute an eventual realized time.
- IV uses `symbol,observed_at,available_at,annual_iv`. Annual IV is decimal, so 25% is 0.25.
  Select a consistent definition across names and dates, such as a 30-day constant-maturity ATM
  series. The study measures the series provided and does not infer or validate its construction.
- Sessions use `opens_at,closes_at` for the matching exchange, from before the first possible
  entry through the first session close at or after the last scheduled announcement.

Define the event session as the first session whose close is at or after the scheduled announcement.
An after-close announcement is therefore assigned to the next session. Entry uses the schedule
available at the close ten sessions before that event session by default. Exit defaults to
one session before it. Marks must be observed within the same session, available by its close,
and observed no more than 30 minutes before the close by default. Use the most recently observed
eligible mark and then the latest eligible publication of it.

If a revision becomes known after entry and before or at exit, classify the event as changed.
Events missing timely schedules or IV are reported with their own coverage status.
Summary statistics use measured events. Missing snapshots and revised schedules may create
selection effects. Supply the researched universe and event history as they existed at each date
to address survivorship. This workflow measures changes in IV. It does not model a ratio
double diagonal's delta, gamma, timing, quotes, execution costs, or realized P/L.

## Options chain exposure

The chain CSV is for one underlying and contains
`contract,right,strike,expires_at,multiplier,open_interest,oi_available_at,greeks_available_at,delta,gamma,vanna,charm`.
Use actual publication times with offsets. Preserve each matched row as it was known, including
revisions. Set the expiration timestamp to the end of the contract's usable exposure period,
using the correct AM or PM contract convention. The snapshot includes the latest published
nonexpired row per contract with both timestamps at or before the cutoff. The optional expiration
limit allows focused slices, including same-day expiries. The report includes the range of
selected publication timestamps. Use spot as observed at the same cutoff.

Input Greeks are for a long option per underlying unit. Delta is per spot unit, gamma is
the change in delta per spot unit, vanna is the change in delta per 1.00 change in annual IV,
and charm is the change in delta per elapsed calendar day. Normalize provider conventions
before import. Signed units are open interest multiplied by the contract multiplier and the
sign assigned by the user-selected call/put positioning assumption.

- Delta dollars are signed units × delta × spot.
- Gamma exposure estimates change in delta-dollar exposure per 1% spot shock at the current
  spot conversion, using signed units × gamma × spot² ÷ 100.
- Vanna exposure estimates delta dollars per +1 percentage point of IV, using
  signed units × vanna × spot ÷ 100.
- Charm exposure estimates delta dollars per elapsed calendar day, using
  signed units × charm × spot.

Call and put centroids weight strikes by contract open interest within each side. The optional
threshold compares the absolute strike gap. This is a single-snapshot positioning model.
Open interest does not identify dealer holdings, intraday trades can change positions, and
a small centroid gap does not establish a pinning probability or price forecast.

## Paper journal

Initialize a one-account USD ledger, then record manual simulated fills in timestamp order.
Use a unique fill ID for each execution. An exact retry returns the recorded fill. Reusing an
ID with changed terms fails. Positions are whole shares, long only, with cash and inventory
checks in the same transaction as each recorded fill.

Amounts and fees are tracked in cents. Prices accept four decimal places and extended amounts
and partial FIFO basis are rounded to cents. Entry fees increase the purchase lot basis.
Exit fees reduce proceeds in realized P/L. The remaining basis stays with the open lot.
The journal returns cash, open shares and basis, per-sale and aggregate realized P/L, and fills.

The `portfolio` command reports current positions, cash, market value, account equity,
and realized and unrealized FIFO P/L. Supply a common timezone-aware timestamp and repeat
`--mark SYMBOL PRICE` for each open position. Marks are manual USD prices with up to four
decimal places. The timestamp must be at or after the most recent fill. Any unpriced open
position is listed under `missing_marks` and portfolio-wide valuation and total P/L are null.
The report reads the current ledger in one transaction and does not store or retrieve prices.

This is local, manual paper bookkeeping. Broker routing, automatic simulation fills, historical valuations,
transfers, corporate actions, multi-currency, reconciliation, and tax reporting remain
outside the ledger.
