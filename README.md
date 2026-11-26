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
