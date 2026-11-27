"""Completed daily USD spot candles from Coinbase Exchange."""
import csv
from datetime import datetime, time, timedelta, timezone
from hashlib import sha256
from io import StringIO
import json
import re
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from market_data import AssetClass, Bar

MAX_BYTES = 256 * 1024


class CoinbaseDaily:
    def bars(self, instrument, start, end):
        if (instrument.asset_class != AssetClass.CRYPTO or instrument.currency != "USD"
                or not re.fullmatch(r"[A-Z0-9]{2,12}-USD", instrument.symbol)):
            raise ValueError("Coinbase research supports USD spot pairs such as SOL-USD.")
        if not 1 <= (end - start).days <= 299 or end > datetime.now(timezone.utc).date():
            raise ValueError("Choose up to 299 completed UTC days, excluding the end date.")
        start_at = datetime.combine(start, time.min, timezone.utc)
        end_at = datetime.combine(end, time.min, timezone.utc)
        query = urlencode({"start": start_at.isoformat(), "end": end_at.isoformat(), "granularity": 86400})
        source = f"https://api.exchange.coinbase.com/products/{instrument.symbol}/candles?{query}"
        try:
            with urlopen(Request(source, headers={"Accept": "application/json",
                                                  "User-Agent": "FishingForAlphas/1"}), timeout=8) as response:
                payload = response.read(MAX_BYTES + 1)
        except (URLError, TimeoutError) as exc:
            raise ValueError("Coinbase daily candles are currently unavailable for this request.") from exc
        if len(payload) > MAX_BYTES:
            raise ValueError("Coinbase response exceeded the candle response limit.")
        try:
            candles = json.loads(payload)
        except ValueError as exc:
            raise ValueError("Coinbase returned an invalid candle response.") from exc
        if not isinstance(candles, list):
            raise ValueError("Coinbase returned an invalid candle response.")
        bars = {}
        for row in candles:
            if not isinstance(row, list) or len(row) != 6 or type(row[0]) is not int:
                raise ValueError("Coinbase returned an invalid candle row.")
            try:
                timestamp = datetime.fromtimestamp(row[0], timezone.utc)
                if not start_at <= timestamp < end_at:
                    continue
                if timestamp.time() != time.min or timestamp in bars:
                    raise ValueError("Misaligned or duplicate daily candle")
                bars[timestamp] = Bar(timestamp, float(row[3]), float(row[4]))
            except (ValueError, TypeError, OSError, OverflowError) as exc:
                raise ValueError("Coinbase returned an invalid candle row.") from exc
        missing = [start + timedelta(days=offset) for offset in range((end - start).days)
                   if start_at + timedelta(days=offset) not in bars]
        if missing:
            raise ValueError(f"Coinbase coverage is missing {len(missing)} UTC days, starting {missing[0]}.")
        output = StringIO(newline="")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("date", "open", "close"))
        for bar in sorted(bars.values(), key=lambda row: row.timestamp):
            writer.writerow((bar.timestamp.date().isoformat(), bar.open, bar.close))
        return output.getvalue().encode(), {"url": source, "raw_sha256": sha256(payload).hexdigest(),
                                          "provider": "Coinbase Exchange"}
