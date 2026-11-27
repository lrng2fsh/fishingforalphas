"""Align external event publications to completed Coinbase daily candle history."""
from datetime import date, timedelta
from hashlib import sha256
from math import isfinite
from statistics import mean, stdev

from market_data import AssetClass, Instrument
from point_in_time import csv_rows, utc_timestamp
from research import load_csv
from workstation.coinbase import CoinbaseDaily


def crypto_event_study(plan, events):
    start, end = date.fromisoformat(plan["start"]), date.fromisoformat(plan["end"])
    days = plan["holding_days"]
    if not 1 <= days < (end - start).days <= 299:
        raise ValueError("Choose a holding period shorter than the 2–299 day candle window.")

    publications = set()
    for line, row in csv_rows(events, ("available_at",)):
        try:
            stamp = utc_timestamp(row["available_at"])
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"Invalid event availability timestamp on line {line}.") from exc
        if stamp in publications:
            raise ValueError(f"Duplicate event availability timestamp on line {line}.")
        publications.add(stamp)
    if not publications:
        raise ValueError("Supply at least one event publication timestamp.")

    instrument = Instrument(plan["symbol"], AssetClass.CRYPTO)
    candles, source = CoinbaseDaily().bars(instrument, start, end)
    opens = {bar.timestamp.date(): bar.open for bar in load_csv(candles)}
    holding = timedelta(days=days)
    returns = {day: opens[day + holding] / price - 1
               for day, price in opens.items() if day + holding in opens}
    if not all(isfinite(value * 100) for value in returns.values()):
        raise ValueError("The candle price ratios exceed the supported numeric range.")

    observations = []
    measured = {}
    for stamp in sorted(publications):
        try:
            entry = stamp.date() + timedelta(days=1)
            exit_day = entry + holding
        except OverflowError as exc:
            raise ValueError("Event date exceeds the supported range.") from exc
        value = returns.get(entry)
        observations.append({"available_at": stamp.isoformat(), "entry_date": entry.isoformat(),
                             "exit_date": exit_day.isoformat(), "return": value})
        if value is not None:
            measured[entry] = value
    baseline = [value for day, value in returns.items() if day not in measured]

    def summarize(values):
        values = list(values)
        return {"count": len(values), "mean": mean(values) if values else None,
                "sample_stddev": stdev(values) if len(values) > 1 else None}

    return plan, {
        "title": f"{instrument.symbol} · publication event study",
        "source": {"market": source, "events": {"name": plan["event_source"],
                    "file": plan["events_csv"], "raw_sha256": sha256(events).hexdigest()}},
        "coverage": {"start": start.isoformat(), "end_exclusive": end.isoformat(), "days": len(opens)},
        "evidence": {"events": summarize(measured.values()), "baseline": summarize(baseline),
                     "unmeasured_publications": sum(row["return"] is None for row in observations),
                     "observations": observations},
        "chart": [[day.isoformat(), value * 100] for day, value in measured.items()],
        "notes": ["Entry uses the first UTC daily open strictly after publication. Exit uses the open after the specified holding period.",
                  "Publications with the same entry date count once in the event summary. Publications outside usable candle coverage have no return.",
                  "The baseline uses all other eligible entry dates in the supplied window. Holding windows can overlap. Standard deviations describe dispersion.",
                  "Returns use open-price proxies without fees or slippage. Publication timestamps and event source are user-supplied."],
    }
