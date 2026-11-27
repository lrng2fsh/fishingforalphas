"""Chronological holdout research for a single cash instrument."""
import argparse
import csv
from datetime import date, datetime, timezone
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

from engine import backtest
from market_data import AssetClass, Bar, Instrument, cash_records


def parse_timestamp(value):
    value = value.strip()
    if len(value) == 10:
        session = date.fromisoformat(value)
        return datetime(session.year, session.month, session.day, tzinfo=timezone.utc)
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() is None:
        raise ValueError("Intraday timestamps require a UTC offset")
    return timestamp.astimezone(timezone.utc)


def load_csv(payload):
    reader = csv.DictReader(StringIO(payload.decode("utf-8-sig"), newline=""))
    columns = reader.fieldnames or []
    if len(columns) != len(set(columns)) or not {"date", "open", "close"} <= set(columns):
        raise ValueError("CSV requires unique headers and date, open, close columns")
    bars = []
    for row in reader:
        try:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("Unexpected column count")
            bar = Bar(parse_timestamp(row["date"]), float(row["open"]), float(row["close"]))
            if bars and bars[-1].timestamp >= bar.timestamp:
                raise ValueError("Dates must be unique and increasing in UTC")
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
        bars.append(bar)
    if not bars:
        raise ValueError("CSV contains no bars")
    return bars


def run_study(payload, instrument, holdout_start, windows, *, cash=10000., fee_bps=5.):
    """Choose a window before the cutoff and score only that window on the holdout."""
    if not windows or any(type(window) is not int or window < 2 for window in windows):
        raise ValueError("Provide one or more integer windows of at least 2")
    windows = sorted(set(windows))
    records = cash_records(instrument, load_csv(payload))
    cutoff = parse_timestamp(holdout_start).isoformat()
    split = next((index for index, bar in enumerate(records) if bar["date"] >= cutoff),
                 len(records))
    if split <= max(windows) or split >= len(records):
        raise ValueError("Need more training bars than the largest window and at least one holdout bar")

    training = []
    for window in windows:
        result = backtest(records[:split], window, cash=cash, fee_bps=fee_bps)
        training.append({"window": window, "return": result["return"],
                         "max_drawdown": result["max_drawdown"]})
    winner = max(training, key=lambda score: (score["return"], -score["window"]))
    window = winner["window"]
    # Carry historical closes across the boundary, with a fresh cash account.
    holdout_records = records[split - window:]
    holdout = backtest(holdout_records, window, cash=cash, fee_bps=fee_bps, warmup=window)
    sensitivity = []
    for scenario, rate in (("no_fees", 0), ("requested_fees", fee_bps), ("double_fees", 2 * fee_bps)):
        row = {"scenario": scenario, "fee_bps_per_side": rate}
        try:
            if rate >= 10000:
                raise ValueError("Fee must be below 10,000 basis points per side.")
            result = holdout if rate == fee_bps else backtest(
                holdout_records, window, cash=cash, fee_bps=rate, warmup=window)
        except ValueError as exc:
            row["unavailable"] = str(exc)
        else:
            row.update({"return": result["return"], "max_drawdown": result["max_drawdown"]})
        sensitivity.append(row)
    return {
        "strategy": "close-above-sma-v1",
        "instrument": {"symbol": instrument.symbol, "asset_class": instrument.asset_class.value,
                       "currency": instrument.currency},
        "csv_sha256": sha256(payload).hexdigest(),
        "holdout_cutoff_utc": cutoff,
        "training_last_bar": records[split - 1]["date"],
        "training_bar_count": split,
        "holdout_bar_count": len(records) - split,
        "initial_cash": cash,
        "fee_bps_per_side": fee_bps,
        "training_scores": training,
        "selected_window": window,
        "holdout_fee_sensitivity": sensitivity,
        "holdout": holdout,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--asset", choices=["equity", "crypto"], required=True)
    parser.add_argument("--holdout-start", required=True)
    parser.add_argument("--windows", nargs="+", type=int, required=True)
    parser.add_argument("--cash", type=float, default=10000.)
    parser.add_argument("--fee-bps", type=float, default=5.)
    args = parser.parse_args()
    try:
        instrument = Instrument(args.symbol, AssetClass(args.asset))
        result = run_study(args.csv.read_bytes(), instrument, args.holdout_start, args.windows,
                           cash=args.cash, fee_bps=args.fee_bps)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
