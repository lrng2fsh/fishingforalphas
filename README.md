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

## Conversational research workstation

Run the local workstation with Python 3.12. It uses the standard library and binds to
loopback. Keep the SQLite file and data outside the source tree.

```sh
python -m workstation --db /path/to/research.sqlite --theta-sample /path/to/td_sample/STOCK/ohlc.csv
```

Open [the workstation](http://127.0.0.1:8765). Get the original sample from
[ThetaData](https://thetadata.net/docs/Articles/Getting-Started/Sample-Data.html).
The expected input is the extracted stock minute OHLC file. The workspace assumes
exchange-local bar open timestamps and bar-close availability. It replays one complete
regular session. The sample does not identify its ticker in the CSV.

- **Replay the ThetaData sample with a 15-minute ORB** displays observed closes, simulated
  fills, coverage, costs and assumptions.
- **Use a 30-minute range** or **Double fees** changes the selected replay and saves a new
  run with the parent ID and changed inputs. A changed sample hash requires a fresh replay.
- **Show an example options payoff** shows an interactive single-expiry call spread with
  illustrative legs and commissions. This workflow can run without the sample file.

The latest 30 completed runs appear in the sidebar and survive restarts. Run evidence
records the raw sample hash, normalized input hashes, plan and output. To reproduce a
replay, retain the original vendor file and the code revision. Vendor data is supplied
locally by the operator.

The workstation currently uses a bounded prompt parser and a local single-user workflow.
General model-assisted planning, additional data providers, and customer release gates
are tracked in [the product specification](PRODUCT_SPEC.md).

Use **SOL holdout** to run a daily spot crypto study from Coinbase Exchange. To change
the pair or dates, enter a prompt such as
`Test SOL-USD from 2025-08-01 to 2025-12-01 with holdout from 2025-10-01`.
The workflow requires network access and up to 299 completed UTC daily candles.
It reports coverage gaps, chooses among 5-, 10- and 20-day SMA rules using training data,
and displays holdout equity and buy-and-hold comparison. The end date is exclusive.

Open **Analyze an options chain CSV** to inspect timestamp-filtered gamma, vanna, charm,
delta and open-interest-weighted centroids by strike. The form requires a named source
and explicit positioning assumption. See the [chain data contract](docs/research-foundation.md#options-chain-exposure).
The upload stays local. History saves the input hash, parameters and aggregate evidence.
Retain the CSV separately to reproduce the result.

Enter a custom single-expiration position in the prompt, for example
`Payoff: buy 1 call 100 at 4, sell 1 call 110 at 1.50`.
The prompt assumes USD, standard 100-share contracts and $0.65 entry commission per contract.

Open **Model a multi-expiry position** to enter dated legs, volatility and an optional
parallel IV shift. The workstation shows a spot-sensitivity curve, position value and
Greeks. This workflow requires QuantLib from `requirements-api.txt` and models European
cash-settled contracts through the first expiration.

Open **Study pre-earnings IV expansion** to upload earnings schedules, IV snapshots and
exchange sessions. Enter the historical source labels, IV definition, entry and exit
offsets and maximum snapshot age. The study lists measured and skipped events, with
point-in-time provenance in saved evidence. See the
[earnings data contract](docs/research-foundation.md#pre-earnings-implied-volatility).
