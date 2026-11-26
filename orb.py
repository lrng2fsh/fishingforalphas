"""Replay a long-only opening range breakout on historical equity bars."""
import argparse
from datetime import timedelta
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from point_in_time import CsvBarHistory, load_sessions


def _session_bars(bars_by_open, session, step):
    duration = session.closes_at - session.opens_at
    if duration % step:
        raise ValueError("Session length must be a multiple of the bar interval")
    bars = []
    for index in range(duration // step):
        opens_at = session.opens_at + index * step
        bar = bars_by_open.pop(opens_at, None)
        if bar is None or bar.closes_at != opens_at + step:
            raise ValueError(f"Missing or misaligned bar at {opens_at.isoformat()}")
        bars.append(bar)
    return bars


def run_orb(bars_csv, sessions_csv, *, symbol, source, interval_minutes, range_minutes,
            cash=10000., fee_bps=5.):
    if not symbol.strip() or not source.strip():
        raise ValueError("Symbol and source are required")
    if (type(interval_minutes) is not int or type(range_minutes) is not int
            or not 0 < interval_minutes <= range_minutes <= 1440
            or range_minutes % interval_minutes):
        raise ValueError("Opening range must be a positive multiple of the bar interval")
    if not isfinite(cash) or cash <= 0 or not isfinite(fee_bps) or not 0 <= fee_bps < 10000:
        raise ValueError("Invalid initial cash or fees")
    initial_cash = cash
    step = timedelta(minutes=interval_minutes)
    range_count = range_minutes // interval_minutes
    rate = fee_bps / 10000
    history = CsvBarHistory(bars_csv)
    bars_by_open = {bar.opens_at: bar for bar in history.first_publications()}
    trades = []
    daily_equity = []
    peak = cash
    session_drawdown = 0.
    for session in load_sessions(sessions_csv):
        bars = _session_bars(bars_by_open, session, step)
        if len(bars) < range_count + 3:
            raise ValueError("Session needs opening range, signal, entry, and exit bars")
        opening_range = bars[:range_count]
        threshold = max(bar.high for bar in opening_range)
        range_known_at = max(bar.available_at for bar in opening_range)
        exit_bar = bars[-1]
        # Start after the first bar outside the opening range has closed.
        for index in range(range_count + 1, len(bars) - 1):
            signal, entry = bars[index - 1:index + 1]
            if max(range_known_at, signal.available_at) > entry.opens_at or signal.close <= threshold:
                continue
            units = cash / entry.open / (1 + rate)
            gross_proceeds = units * exit_bar.open
            proceeds = gross_proceeds * (1 - rate)
            if not 0 < units < float("inf") or not isfinite(gross_proceeds):
                raise ValueError("Trade values exceed the supported numeric range")
            trades.append({
                "session_open": session.opens_at.isoformat(),
                "opening_range_high": threshold,
                "signal_bar_close": signal.closes_at.isoformat(),
                "signal_known_at": max(range_known_at, signal.available_at).isoformat(),
                "entry_at": entry.opens_at.isoformat(),
                "entry_price": entry.open,
                "exit_at": exit_bar.opens_at.isoformat(),
                "exit_price": exit_bar.open,
                "units": units,
                "fees": units * entry.open * rate + units * exit_bar.open * rate,
                "pnl": proceeds - cash,
            })
            cash = proceeds
            break
        peak = max(peak, cash)
        session_drawdown = max(session_drawdown, 1 - cash / peak)
        daily_equity.append({"session_close": session.closes_at.isoformat(), "equity": cash})
    if bars_by_open:
        raise ValueError("Bars outside the supplied session schedule")
    total_return = cash / initial_cash - 1
    if not isfinite(total_return):
        raise ValueError("Return exceeds the supported numeric range")
    return {
        "strategy": "orb-close-confirmed-v1",
        "data_source": source,
        "symbol": symbol,
        "asset_class": "equity",
        "bars_sha256": sha256(bars_csv).hexdigest(),
        "sessions_sha256": sha256(sessions_csv).hexdigest(),
        "publication_policy": "first-publication-only",
        "interval_minutes": interval_minutes,
        "range_minutes": range_minutes,
        "initial_cash": initial_cash,
        "fee_bps_per_side": fee_bps,
        "ending_cash": cash,
        "return": total_return,
        "session_end_max_drawdown": session_drawdown,
        "session_end_equity": daily_equity,
        "trades": trades,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bars", type=Path)
    parser.add_argument("sessions", type=Path)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--interval-minutes", required=True, type=int)
    parser.add_argument("--range-minutes", required=True, type=int)
    parser.add_argument("--cash", default=10000., type=float)
    parser.add_argument("--fee-bps", default=5., type=float)
    args = parser.parse_args()
    try:
        result = run_orb(args.bars.read_bytes(), args.sessions.read_bytes(), symbol=args.symbol,
                         source=args.source, interval_minutes=args.interval_minutes,
                         range_minutes=args.range_minutes, cash=args.cash, fee_bps=args.fee_bps)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
