"""Translate supported research prompts into deterministic, auditable runs."""
import csv
from datetime import datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import re
from zoneinfo import ZoneInfo

from options_lab import ExpirationPayoff, OptionLeg
from orb import run_orb
from point_in_time import csv_rows

NEW_YORK = ZoneInfo("America/New_York")
SAMPLE_LIMIT = 2 * 1024 * 1024
SUPPORT = ("Try ‘Replay the ThetaData sample with a 15-minute ORB’, "
           "‘Use a 30-minute range’, ‘Double fees’, or ‘Show an example options payoff’.")
ORB_PROMPT = re.compile(
    r"(?:replay|backtest|run)(?: the)? thetadata sample"
    r"(?: with (?:a )?(?P<minutes>[0-9]{1,3})[- ]minute (?:orb|opening range breakout))?"
)
RANGE_PROMPT = re.compile(r"(?:use |try )?(?:a )?([0-9]{1,3})[- ]minute(?: range| orb)")
FEE_PROMPT = re.compile(r"(?:use |set fees to )?([0-9]{1,4}(?:\.[0-9]{1,4})?) bps(?: fees)?")
OPTION_PROMPTS = {"show an example options payoff", "options payoff", "example options payoff"}


def parse_prompt(prompt, previous):
    normalized = " ".join(prompt.lower().split()).rstrip(".?!")
    if normalized in OPTION_PROMPTS:
        return {"kind": "payoff", "multiplier": 100, "fee_per_contract": "0.65",
                "legs": [["call", 1, "100", "4"], ["call", -1, "110", "1.50"]]}
    if match := ORB_PROMPT.fullmatch(normalized):
        return {"kind": "orb", "range_minutes": int(match["minutes"] or 15), "fee_bps": 5.}
    if previous is not None and previous["kind"] == "orb":
        if match := RANGE_PROMPT.fullmatch(normalized):
            return {**previous, "range_minutes": int(match[1])}
        if match := FEE_PROMPT.fullmatch(normalized):
            return {**previous, "fee_bps": float(match[1])}
        if normalized == "double fees":
            return {**previous, "fee_bps": previous["fee_bps"] * 2}
    raise ValueError(SUPPORT)


def normalize_theta(payload):
    """Convert one vendor sample session using bar closes as assumed availability."""
    rows = {}
    day = None
    columns = ("timestamp", "open", "high", "low", "close")
    for line, row in csv_rows(payload, columns):
        stamp = datetime.fromisoformat(row["timestamp"])
        if stamp.tzinfo is not None or stamp.second or stamp.microsecond:
            raise ValueError(f"ThetaData line {line} requires an exchange-local minute timestamp")
        if day is None:
            day = stamp.date()
        if stamp.date() != day:
            raise ValueError("Expected one ThetaData sample session")
        if time(9, 30) <= stamp.time() < time(16):
            if stamp in rows:
                raise ValueError(f"Duplicate ThetaData minute at line {line}")
            rows[stamp] = row
    if day is None or len(rows) != 390 or day.weekday() >= 5:
        raise ValueError("Expected all 390 minutes of a single regular sample session")

    start = datetime.combine(day, time(9, 30), NEW_YORK)
    end = datetime.combine(day, time(16), NEW_YORK)
    bars = StringIO(newline="")
    writer = csv.writer(bars, lineterminator="\n")
    writer.writerow(("opens_at", "closes_at", "available_at", *columns[1:]))
    chart = []
    for offset in range(390):
        opens = start + timedelta(minutes=offset)
        closes = opens + timedelta(minutes=1)
        row = rows[opens.replace(tzinfo=None)]
        writer.writerow((opens.isoformat(), closes.isoformat(), closes.isoformat(),
                         *(row[field] for field in columns[1:])))
        chart.append([opens.isoformat(), float(row["close"])])
    sessions = f"opens_at,closes_at\n{start.isoformat()},{end.isoformat()}\n"
    return bars.getvalue().encode(), sessions.encode(), chart, day.isoformat()


def execute(plan, sample_path):
    if plan["kind"] == "payoff":
        legs = tuple(OptionLeg(*leg) for leg in plan["legs"])
        position = ExpirationPayoff(legs, plan["multiplier"], Decimal(plan["fee_per_contract"]))
        evidence = position.summarize()
        prices = [leg.strike for leg in legs]
        width = max(prices) - min(prices)
        points = sorted({max(Decimal(0), min(prices) - width), max(prices) + width,
                         *prices, *evidence["breakeven_prices"]})
        return {"title": "Example call spread · expiration payoff", "evidence": evidence,
                "chart": [[price, position.pnl_at(price)] for price in points],
                "notes": ["Illustrative legs and premiums. P/L includes entry fees.",
                          "Single-expiry intrinsic value model. Prices are in USD."]}
    if sample_path is None:
        raise ValueError("Start the workstation with --theta-sample pointing to STOCK/ohlc.csv.")
    try:
        with sample_path.open("rb") as sample:
            payload = sample.read(SAMPLE_LIMIT + 1)
    except OSError as exc:
        raise ValueError("The configured ThetaData sample could not be read.") from exc
    if len(payload) > SAMPLE_LIMIT:
        raise ValueError("The ThetaData sample exceeds 2 MiB.")
    bars, sessions, chart, day = normalize_theta(payload)
    result = run_orb(bars, sessions, symbol="ThetaData sample equity",
                     source="ThetaData sample bundle / STOCK/ohlc.csv", interval_minutes=1,
                     range_minutes=plan["range_minutes"], fee_bps=plan["fee_bps"])
    return {"title": "ThetaData equity sample · opening range breakout", "chart": chart,
            "evidence": result, "raw_sha256": sha256(payload).hexdigest(),
            "coverage": {"date": day, "timezone": str(NEW_YORK), "regular_minutes": len(chart)},
            "notes": ["One regular session from the vendor sample. The CSV has no ticker field.",
                      "Bar availability is assumed at bar close. Native publication and revision histories are absent.",
                      "Long only, one trade at most, with next-bar open entry and final-bar open exit proxies.",
                      "Fractional shares and all available cash. Quote spreads and market impact are unmodeled.",
                      "Single-session replay is insufficient to judge strategy performance."]}
