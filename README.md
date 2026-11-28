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

Configure the model before starting the workstation:

- Set `FFA_PLANNER_MODEL` to a model available at your provider.
- Set `FFA_PLANNER_API_KEY` if the endpoint requires authentication.
- Set `FFA_PLANNER_URL` to the full Chat Completions endpoint for a compatible hosted
  or local provider. It defaults to OpenAI. Local HTTP endpoints must use loopback.
- Set `FFA_PLANNER_RESPONSE_FORMAT` to `json_schema` if the endpoint accepts the
  workstation's tool schema, or `json_object` if it supports JSON mode. The default
  `text` requests JSON in the instructions. Every mode validates the plan before dispatch.
- Set `FFA_PLANNER_TIMEOUT_SECONDS` to a whole number from 1 to 300 for slower models.
  The default is 20 seconds.

The model receives the prompt, tool catalog, attachment filenames and relevant prior
run context. Raw CSV contents are processed locally. Use a local model if the prompt
or filenames contain sensitive information.

Open **Run evidence and inputs** for the provider host, requested model, available
provider-reported model and fingerprint, and reported token counts. The receipt stays
with the saved run and its JSON export after the model disconnects. Counts are in
tokens. This receipt covers planning calls that produced a saved run.

To qualify a local model, start a compatible inference server and set the explicit
loopback URL. The following configuration was tested on CPU with llama.cpp build
`b12818` and Qwen's `Qwen2.5-7B-Instruct-GGUF` revision
`bb5d59e06d9551d752d08b292a50eb208b07ab1f`. Place both Q4_K_M shards together.

```sh
llama-server --offline -ngl 0 -t 7 -c 8192 --parallel 1 --temp 0 --seed 42 \
  -m /path/to/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf \
  --alias qwen2.5-7b-instruct-q4_k_m --host 127.0.0.1 --port 18567
```

In a second shell, run the live model acceptance checks against the original sample.

```sh
FFA_PLANNER_MODEL=qwen2.5-7b-instruct-q4_k_m \
FFA_PLANNER_URL=http://127.0.0.1:18567/v1/chat/completions \
FFA_PLANNER_RESPONSE_FORMAT=json_schema FFA_PLANNER_TIMEOUT_SECONDS=100 \
FFA_THETA_ACCEPTANCE_CSV=/path/to/STOCK/ohlc.csv FFA_VERIFY_LOCAL_MODEL=1 \
python -m unittest -v test_workstation_local_model
```

The checks ask for two fee-adjusted ORB replays, a linked change to the opening range,
and expiration payoffs for two long puts and an unequal-quantity call spread. They
verify the resulting inputs, fills and P/L through the workstation HTTP API. Run them
again when changing models.

Ask a research question in your own words. For example, ask to compare 15- and 30-minute
opening ranges on the configured ThetaData sample after 5 basis points of fees per side.
The planner can compose up to six tool calls and pass results from earlier steps into
later calculations. The result selector shows each step. The latest 30 completed runs
survive restarts, with the proposed plan, resolved arguments, results and source hashes.
A follow-up includes the saved step currently displayed and the surrounding plan.
For example, select the 30-minute replay and ask to rerun just that range at 12 bps
per side. Open **Changes from selected parent step** to inspect the before-and-after
resolved inputs and recorded source hashes for each comparable result. Use **Open
parent step** to return to the original evidence. The JSON export retains this
comparison. API clients can send a one-based `parent_step` with `parent_id`.
Omitting the step keeps the entire prior run as context.

If a step fails, independent
steps still run and dependent steps show which results were unavailable. Use **Download
run evidence** to export the entire saved run, including all steps and chart data.

To replay a long-only equity ORB across multiple historical sessions, attach a bars CSV
(`opens_at,closes_at,available_at,open,high,low,close`) and a session schedule CSV
(`opens_at,closes_at`). Use timestamps with UTC offsets. For example, ask to compare
15- and 30-minute opening ranges on SPY using `bars.csv` and `sessions.csv`, five-minute
bars, 5 bps per side and the dataset's source label. The workstation saves the
session-end equity curve, simulated fills and hashes of both inputs.

For crypto, try asking how a 5-, 10- and 20-day SMA strategy on SOL-USD from August through
November 2025 performed against buy-and-hold using October 1 as the holdout cutoff.
The Coinbase tool supports up to 299 completed UTC daily candles and reports missing
coverage. The end date is exclusive. The workspace shows all training candidates and screens
only the selected window on the holdout. The rule passes this screen if it has a
simulated fill and outperforms buy and hold after modeled fees.

Each saved SMA holdout checks its evaluation dates against completed Coinbase daily
studies for the same symbol in this workstation. Training, holdout and publication
event-study dates count, even across conversations, revised prices or changed fees.
Overlaps within one proposed plan are labeled separately. An overlapping period
requires fresh dates for a new out-of-sample claim. The original benchmark result
and candidate scores remain available. Under **Run evidence and inputs**, open a
matching study at its original step to inspect the overlap. Earlier saved studies
contribute to the check and retain their original evidence.

For a cross-source event study, attach an events CSV with an `available_at` column
containing offset-aware publication timestamps. Ask for SOL-USD returns after those
publications, name the event source, and give a Coinbase candle date window and a holding
period in days. The study measures from the first UTC daily open strictly after publication
to the open after the holding period. Compare event returns with other eligible entry dates,
inspect skipped events in the saved evidence, and retain the original CSV to reproduce the
run. Returns exclude trading costs and holding windows can overlap.

Attach a UTF-8 `.txt` or `.md` document and ask to inspect a cited line range.
The workstation saves the selected excerpt and a hash of the full uploaded text. The model
receives the filename only. Reattach the file to request other lines in a follow-up.

For a public GitHub text source, paste a `github.com/owner/repo/blob/<40-character-commit>/path.md`
link in the prompt and request a cited line range. The workstation retrieves the pinned
`.md` or `.txt` file from GitHub and saves its URL, revision, hash, and selected lines.
Include the link again to request more lines in a follow-up.

Manual analysis forms remain available when a model is unconfigured. The model can
also use the chain and earnings engines when the corresponding CSVs are attached to
the research prompt. Available sources and tools determine which requests can run.

Open **Analyze an options chain CSV** to inspect timestamp-filtered gamma, vanna, charm,
delta and open-interest-weighted centroids by strike. The form requires a named source
and explicit positioning assumption. See the [chain data contract](docs/research-foundation.md#options-chain-exposure).
The upload stays local. History saves the input hash, parameters and aggregate evidence.
Retain the CSV separately to reproduce the result.

Enter a custom single-expiration position in the prompt, for example
`Payoff: buy 1 call 100 at 4, sell 1 call 110 at 1.50`.
For a reproducible comparison, specify the multiplier and entry commission explicitly.
The payoff chart shows the resolved position, including each leg's direction, contract
count, strike and premium. If a model repeats a named leg with identical terms, that
step reports the ambiguity and independent research steps continue.

Open **Model a multi-expiry position** to enter dated legs, volatility and an optional
parallel IV shift. The workstation shows a spot-sensitivity curve, position value and
Greeks. This workflow requires QuantLib from `requirements-api.txt` and models European
cash-settled contracts through the first expiration.

Open **Study pre-earnings IV expansion** to upload earnings schedules, IV snapshots and
exchange sessions. Enter the historical source labels, IV definition, entry and exit
offsets and maximum snapshot age. The study lists measured and skipped events, with
point-in-time provenance in saved evidence. See the
[earnings data contract](docs/research-foundation.md#pre-earnings-implied-volatility).
