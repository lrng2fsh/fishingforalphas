# FishingForAlphas

Multi-asset quantitative research, strategy discovery, backtesting and execution platform for equities, futures, options and crypto.

## Milestones
1. Market dashboard, normalized data and reproducible strategy backtests.
2. AI strategy discovery from research, videos and repositories.
3. Options lab, volatility, GEX and ORB analytics.
4. Forecasting, portfolio risk and paper execution.
5. Live execution only after explicit approval and risk validation.

Start with a modular Python research engine and browser UI. Evaluate LEAN, VectorBT, QuantLib, CCXT, Kronos and Vibe Trading before adopting dependencies. Label synthetic data, prevent lookahead, include costs, and never imply backtests guarantee future returns.

## Run the research prototype

Use Python 3.12. The CLI and tests use the standard library.

```sh
python -m unittest -v
python -m research bars.csv --asset equity --symbol SPY --holdout-start 2025-10-01 --windows 5 10 20
```

For the browser prototype, run `pip install -r requirements.txt` and `streamlit run app.py`.
Use a CSV with `date,open,close`, ascending unique dates, and completed bars. Intraday timestamps
require a UTC offset. Pick the cutoff and window grid before examining holdout performance.

See [research semantics](docs/research-foundation.md) and [architecture and progress](docs/architecture.md).

## Replay an opening range breakout

```sh
python -m orb bars.csv sessions.csv --symbol SPY --source "vendor dataset version" \
  --interval-minutes 5 --range-minutes 15
```

Generate a regular-session NYSE schedule when your data uses that calendar.

```sh
python -m pip install -r requirements-calendar.txt
python -m exchange_sessions 2026-11-01 2026-11-30 > sessions.csv
```

The Streamlit prototype also offers **ORB replay** for equities. See the
[ORB input contract and fill rules](docs/research-foundation.md#opening-range-breakout-replay).

## Options expiration payoff

Open **Options lab** in the browser prototype. Enter a single underlying and shared expiration,
then add calls or puts with signed quantities, strike prices, and per-unit premiums. The lab
shows the expiration payoff, bounded or unbounded risk, and breakeven prices. The JSON report
includes all position inputs and payoff vertices.

Choose **Multi-expiry scenario** to model calendars and diagonals at a date on or before
the first expiration. Enter IV per leg and apply a parallel IV shift. The worksheet shows
modeled P/L and position Greeks before the first expiration.

## Pre-earnings implied volatility study

Open **Earnings research** or run the CLI with a historical announcement schedule, one
consistently defined IV series, and the exchange sessions covering the study window.

```sh
python -m earnings_research events.csv iv.csv sessions.csv \
  --event-source "announcement history version" --iv-source "IV dataset version" \
  --iv-series "30-day constant-maturity ATM IV" --entry-sessions 10 --exit-sessions 1
```

See the [data contract and decision cutoffs](docs/research-foundation.md#pre-earnings-implied-volatility).

## Local research API

```sh
python -m pip install -r requirements-api.txt
python -m uvicorn research_api:app --host 127.0.0.1 --port 8000
```

Open the [interactive API schema](http://127.0.0.1:8000/docs). Version 1 exposes holdout
studies, ORB replay, earnings IV studies, and options models including chain exposure. Requests are UTF-8 JSON.
CSV fields contain the original CSV text. This development server is for loopback use.

## Options chain exposure

Open **Options lab → Chain exposure**, or run the CLI with a point-in-time chain CSV.

```sh
python -m exposure_research chain.csv --underlying SPX --source "vendor chain version"   --as-of 2026-01-16T18:00:00Z --spot 6000 --positioning calls-long-puts-short
```

Use the [chain data contract and exposure units](docs/research-foundation.md#options-chain-exposure).

## Local paper journal

Record simulated equity fills in a SQLite database. Choose a path outside the repository
for your trading records.

```sh
python -m paper_ledger paper.sqlite init --cash 10000.00
python -m paper_ledger paper.sqlite fill --id demo-buy --time 2026-01-16T15:30:00Z \
  --symbol DEMO --side buy --quantity 10 --price 50.00 --fee 0.65
python -m paper_ledger paper.sqlite journal
python -m paper_ledger paper.sqlite portfolio --time 2026-01-16T21:00:00Z --mark DEMO 52.00
```

The commands above use an illustrative fill. The
[paper journal rules](docs/research-foundation.md#paper-journal) cover the ledger's scope.
