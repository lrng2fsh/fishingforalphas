"""Historical bar revisions and supplied exchange sessions."""
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from io import StringIO
from math import isfinite


def utc_timestamp(value):
    timestamp = datetime.fromisoformat(value.strip())
    if timestamp.utcoffset() is None:
        raise ValueError("Timestamps require an explicit UTC offset")
    return timestamp.astimezone(timezone.utc)


def csv_rows(payload, columns):
    reader = csv.DictReader(StringIO(payload.decode("utf-8-sig"), newline=""), strict=True)
    try:
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)) or not set(columns) <= set(headers):
            raise ValueError(f"CSV requires unique headers and columns {', '.join(columns)}")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"CSV line {reader.line_num}: unexpected column count")
            yield reader.line_num, row
    except csv.Error as exc:
        raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc


@dataclass(frozen=True)
class PublishedBar:
    opens_at: datetime
    closes_at: datetime
    available_at: datetime
    open: float
    high: float
    low: float
    close: float

    def __post_init__(self):
        if any(timestamp.utcoffset() is None for timestamp in
               (self.opens_at, self.closes_at, self.available_at)):
            raise ValueError("Bar timestamps require UTC offsets")
        if not self.opens_at < self.closes_at <= self.available_at:
            raise ValueError("Expected bar open before close and availability at or after close")
        if not all(isfinite(price) and price > 0 for price in
                   (self.open, self.high, self.low, self.close)):
            raise ValueError("Cash instrument prices must be finite and positive")
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError("Inconsistent OHLC prices")


@dataclass(frozen=True)
class Session:
    opens_at: datetime
    closes_at: datetime


class CsvBarHistory:
    """One instrument and interval, with every publication retained."""

    def __init__(self, payload):
        columns = ("opens_at", "closes_at", "available_at", "open", "high", "low", "close")
        versions = {}
        for line, row in csv_rows(payload, columns):
            try:
                bar = PublishedBar(
                    utc_timestamp(row["opens_at"]), utc_timestamp(row["closes_at"]),
                    utc_timestamp(row["available_at"]), float(row["open"]), float(row["high"]),
                    float(row["low"]), float(row["close"]),
                )
                revision_set = versions.setdefault(bar.opens_at, {})
                if bar.available_at in revision_set:
                    raise ValueError("Duplicate publication for the same bar and availability")
                if revision_set and next(iter(revision_set.values())).closes_at != bar.closes_at:
                    raise ValueError("Revisions must preserve bar open and close timestamps")
                revision_set[bar.available_at] = bar
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"CSV line {line}: {exc}") from exc
        if not versions:
            raise ValueError("CSV contains no published bars")
        self._versions = {opens_at: tuple(bar for _, bar in sorted(revisions.items()))
                          for opens_at, revisions in sorted(versions.items())}

    def first_publications(self):
        return tuple(revisions[0] for revisions in self._versions.values())

    def as_of(self, timestamp):
        """Return the newest version of each bar available by an inclusive cutoff."""
        if timestamp.utcoffset() is None:
            raise ValueError("Snapshot timestamp requires a UTC offset")
        snapshot = []
        for revisions in self._versions.values():
            published = next((bar for bar in reversed(revisions)
                              if bar.available_at <= timestamp), None)
            if published is not None:
                snapshot.append(published)
        return tuple(snapshot)


def load_sessions(payload):
    sessions = []
    for line, row in csv_rows(payload, ("opens_at", "closes_at")):
        try:
            session = Session(utc_timestamp(row["opens_at"]), utc_timestamp(row["closes_at"]))
            if session.opens_at >= session.closes_at:
                raise ValueError("Session open must precede close")
            if sessions and sessions[-1].closes_at > session.opens_at:
                raise ValueError("Sessions must be increasing and non-overlapping")
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"CSV line {line}: {exc}") from exc
        sessions.append(session)
    if not sessions:
        raise ValueError("CSV contains no sessions")
    return sessions
