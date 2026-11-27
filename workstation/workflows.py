"""Translate supported research prompts into deterministic, auditable runs."""
import csv
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import re
from zoneinfo import ZoneInfo

from earnings_research import run_study as run_earnings_study
from exposure_research import run_exposure
from market_data import AssetClass, Instrument
from option_scenarios import DatedLeg, OptionScenario
from options_lab import ExpirationPayoff, OptionLeg
from orb import run_orb
from point_in_time import csv_rows
from research import load_csv, parse_timestamp, run_study
from workstation.coinbase import CoinbaseDaily

NEW_YORK = ZoneInfo("America/New_York")
SAMPLE_LIMIT = 2 * 1024 * 1024
SUPPORT = ("Try ‘Replay the ThetaData sample with a 15-minute ORB’, "
           "‘Use a 30-minute range’, ‘Double fees’, ‘Show an example options payoff’, or use the SOL holdout preset.")
ORB_PROMPT = re.compile(
    r"(?:replay|backtest|run)(?: the)? thetadata sample"
    r"(?: with (?:a )?(?P<minutes>[0-9]{1,3})[- ]minute (?:orb|opening range breakout))?"
)
RANGE_PROMPT = re.compile(r"(?:use |try )?(?:a )?([0-9]{1,3})[- ]minute(?: range| orb)")
FEE_PROMPT = re.compile(r"(?:use |set fees to )?([0-9]{1,4}(?:\.[0-9]{1,4})?) bps(?: fees)?")
COINBASE_PROMPT = re.compile(
    r"test ([a-z0-9]{2,12}-usd) from ([0-9]{4}-[0-9]{2}-[0-9]{2})"
    r" to ([0-9]{4}-[0-9]{2}-[0-9]{2}) with holdout from ([0-9]{4}-[0-9]{2}-[0-9]{2})"
)
PAYOFF_LEG = re.compile(r"(buy|sell) ([0-9]{1,6}) (call|put)s? ([0-9]+(?:\.[0-9]+)?) at ([0-9]+(?:\.[0-9]+)?)")
OPTION_PROMPTS = {"show an example options payoff", "options payoff", "example options payoff"}


def parse_prompt(prompt, previous):
    normalized = " ".join(prompt.lower().split()).rstrip(".?!")
    if match := COINBASE_PROMPT.fullmatch(normalized):
        symbol, start, end, cutoff = match.groups()
        if not date.fromisoformat(start) < date.fromisoformat(cutoff) < date.fromisoformat(end):
            raise ValueError("The holdout cutoff must be inside the requested dates.")
        return {"kind": "holdout", "symbol": symbol.upper(), "start": start, "end": end,
                "holdout_start": cutoff, "windows": [5, 10, 20], "fee_bps": 10.}
    if normalized.startswith("payoff:"):
        legs = []
        for fragment in normalized.removeprefix("payoff:").split(","):
            match = PAYOFF_LEG.fullmatch(fragment.strip())
            if not match:
                raise ValueError("Use: Payoff: buy 1 call 100 at 4, sell 1 call 110 at 1.50")
            side, quantity, right, strike, premium = match.groups()
            legs.append([right, int(quantity) * (1 if side == "buy" else -1), strike, premium])
        return {"kind": "payoff", "multiplier": 100, "fee_per_contract": "0.65", "legs": legs}
    if normalized in OPTION_PROMPTS:
        return {"kind": "payoff", "illustrative": True, "multiplier": 100, "fee_per_contract": "0.65",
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
    if plan["kind"] == "holdout":
        instrument = Instrument(plan["symbol"], AssetClass.CRYPTO)
        start, end = date.fromisoformat(plan["start"]), date.fromisoformat(plan["end"])
        payload, source = CoinbaseDaily().bars(instrument, start, end)
        evidence = run_study(payload, instrument, plan["holdout_start"], plan["windows"],
                             fee_bps=plan["fee_bps"])
        cutoff = parse_timestamp(plan["holdout_start"])
        holdout_bars = [bar for bar in load_csv(payload) if bar.timestamp >= cutoff]
        rate = plan["fee_bps"] / 10000
        evidence["holdout_buy_and_hold_return"] = (
            holdout_bars[-1].close / holdout_bars[0].open / (1 + rate) - 1
        )
        return {"title": f"{plan['symbol']} · chronological SMA holdout", "source": source,
                "coverage": {"start": plan["start"], "end_exclusive": plan["end"],
                             "days": (end - start).days, "timezone": "UTC"},
                "evidence": evidence,
                "chart": [[point["date"], point["equity"]] for point in evidence["holdout"]["equity"]],
                "notes": ["Daily Coinbase Exchange USD spot candles. The end date is exclusive.",
                          "The SMA window is selected by training return before the holdout date.",
                          "Prior daily close signals use next daily open proxies, with modeled fees.",
                          "Long only with fractional sizing, no spread or impact model.",
                          "Ending equity marks any open position at the final close.",
                          "Buy and hold includes the initial buy fee and marks at the final close."]}
    if plan["kind"] == "payoff":
        legs = tuple(OptionLeg(*leg) for leg in plan["legs"])
        position = ExpirationPayoff(legs, plan["multiplier"], Decimal(plan["fee_per_contract"]))
        evidence = position.summarize()
        prices = [leg.strike for leg in legs]
        width = max(max(prices) - min(prices), max(prices) / 10)
        points = sorted({max(Decimal(0), min(prices) - width), max(prices) + width,
                         *prices, *evidence["breakeven_prices"]})
        illustrative = plan.get("illustrative", False)
        title = "Example call spread · expiration payoff" if illustrative else "Custom position · expiration payoff"
        return {"title": title, "evidence": evidence,
                "chart": [[price, position.pnl_at(price)] for price in points],
                "notes": [("Illustrative" if illustrative else "User-supplied") +
                          " legs and premiums. P/L includes entry fees.",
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

def analyze_chain(body):
    """Validate browser chain inputs and save derived evidence with source provenance."""
    required = {"underlying", "source", "as_of", "positioning", "spot", "chain_csv"}
    optional = {"expiry_limit", "convergence_threshold"}
    if not isinstance(body, dict) or not required <= body.keys() <= required | optional:
        raise ValueError("Supply chain CSV, underlying, source, cutoff, spot and positioning.")
    plan = {"kind": "exposure"}
    for key in ("underlying", "source", "as_of", "positioning", "expiry_limit"):
        value = body.get(key)
        if key == "expiry_limit" and value in ("", None):
            continue
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 200:
            raise ValueError(f"Invalid {key.replace('_', ' ')}.")
        plan[key] = value.strip()
    for key in ("spot", "convergence_threshold"):
        value = body.get(key)
        if key == "convergence_threshold" and value is None:
            continue
        if type(value) not in (int, float):
            raise ValueError(f"Invalid {key.replace('_', ' ')}.")
        plan[key] = float(value)
    raw = body["chain_csv"]
    if not isinstance(raw, str) or not raw.strip() or raw.count("\n") > 12000:
        raise ValueError("Supply a chain CSV with at most 12,000 data rows.")
    fields = {key: value for key, value in plan.items() if key != "kind"}
    evidence = run_exposure(raw.encode(), **fields)
    result = {"title": f"{plan['underlying']} · options chain exposure", "evidence": evidence,
              "notes": ["Only unexpired contracts with open interest and Greeks available by the cutoff are included.",
                        "Signed exposure uses the selected positioning assumption.",
                        "Centroids are open-interest-weighted strike averages. Their gap is descriptive.",
                        "Retain the source CSV to reproduce this run. The saved evidence records its hash."]}
    return plan, result

def analyze_scenario(body):
    required = {"valuation_date", "spot", "rate", "dividend_yield", "volatility_shift", "legs"}
    if not isinstance(body, dict) or body.keys() != required:
        raise ValueError("Supply the valuation date, spot, rates, volatility shift and legs.")
    inputs = {}
    for key in ("spot", "rate", "dividend_yield", "volatility_shift"):
        if type(body[key]) not in (int, float):
            raise ValueError(f"Invalid {key.replace('_', ' ')}.")
        inputs[key] = float(body[key])
    if not isinstance(body["valuation_date"], str):
        raise ValueError("Supply an ISO valuation date.")
    valuation_date = date.fromisoformat(body["valuation_date"])
    if not isinstance(body["legs"], list) or not 1 <= len(body["legs"]) <= 12:
        raise ValueError("Supply between 1 and 12 legs.")
    legs = []
    for row in body["legs"]:
        if (not isinstance(row, list) or len(row) != 6 or not isinstance(row[4], str)
                or type(row[5]) not in (int, float)):
            raise ValueError("Invalid scenario leg.")
        right, quantity, strike, premium, expiration, iv = row
        legs.append(DatedLeg(OptionLeg(right, quantity, strike, premium),
                             date.fromisoformat(expiration), float(iv)))
    position = OptionScenario(legs, multiplier=100, fee_per_contract="0.65")
    spot = inputs["spot"]
    shocks = {key: inputs[key] for key in ("rate", "dividend_yield", "volatility_shift")}
    try:
        evidence = position.evaluate(valuation_date, spot, **shocks)
        prices = sorted({min(10**12, max(0.000001, spot * (80 + point) / 100))
                         for point in range(41)})
        chart = [[tested, position.evaluate(valuation_date, tested, **shocks)["pnl"]]
                 for tested in prices]
    except ModuleNotFoundError as exc:
        if exc.name != "QuantLib":
            raise
        raise ValueError("Install QuantLib from requirements-api.txt to run this scenario.") from exc
    except RuntimeError as exc:
        raise ValueError("The valuation engine could not evaluate these inputs.") from exc
    plan = {"kind": "scenario", "valuation_date": valuation_date.isoformat(), **inputs,
            "legs": body["legs"], "multiplier": 100, "fee_per_contract": "0.65"}
    return plan, {"title": "Multi-expiry options scenario", "evidence": evidence, "chart": chart,
                  "notes": ["European cash-settled valuation with user-supplied premiums and volatility.",
                            "One parallel volatility shift applies to all unexpired legs.",
                            "The chart samples underlying prices around the specified spot.",
                            "On the first expiration date, expired legs use intrinsic value and aggregate Greeks are omitted.",
                            "Modeled P/L includes entry fees. Liquidity, early exercise and assignment are outside this model."]}

def analyze_earnings(body):
    files = ("events_csv", "iv_csv", "sessions_csv")
    labels = ("event_source", "iv_source", "iv_series")
    offsets = ("entry_sessions", "exit_sessions", "max_snapshot_age_minutes")
    if not isinstance(body, dict) or body.keys() != set(files + labels + offsets):
        raise ValueError("Supply the three CSVs, source labels, IV definition and session offsets.")
    plan = {"kind": "earnings"}
    for name in labels:
        value = body[name]
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 200:
            raise ValueError(f"Invalid {name.replace('_', ' ')}.")
        plan[name] = value.strip()
    for name in offsets:
        if type(body[name]) is not int:
            raise ValueError(f"Invalid {name.replace('_', ' ')}.")
        plan[name] = body[name]
    payloads = []
    for name in files:
        value = body[name]
        if not isinstance(value, str) or not value.strip() or value.count("\n") > 12000:
            raise ValueError(f"Supply {name.replace('_', ' ')} with at most 12,000 data rows.")
        payloads.append(value.encode())
    evidence = run_earnings_study(*payloads, **{name: plan[name] for name in labels + offsets})
    return plan, {"title": "Pre-earnings implied volatility study", "evidence": evidence,
                  "notes": ["Entry and exit use the configured offsets before the scheduled event session.",
                            "The study checks schedule and IV availability against each session close.",
                            "Coverage lists skipped events and their reasons.",
                            "Changes measure the chosen IV series in volatility points. No position P/L is modeled.",
                            "Keep the source files. The saved study records their hashes and derived observations."]}
