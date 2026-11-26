# Research foundation

Run with Python 3.12: pip install -r requirements.txt; streamlit run app.py.
Tests: python -m unittest -v.

This vertical slice supports CSV-based equity and spot crypto research. Futures and options require instrument-specific contract multipliers, margin, expiry, settlement and execution models before backtesting. Do not use the reference engine for them.

Next: evaluate LEAN for event-driven multi-asset execution, VectorBT for vectorized research, QuantLib for derivatives, CCXT for crypto, Kronos for forecasting, and Vibe Trading for AI research. Check licenses and validate integration against fixtures before adoption. Build provider adapters, point-in-time datasets, strategy specifications and walk-forward evaluation. AI-generated strategies must be validated before paper trading; live trading remains disabled.
