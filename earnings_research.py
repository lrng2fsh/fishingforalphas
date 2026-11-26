"""Measure point-in-time pre-earnings IV expansion from supplied histories."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from statistics import median

from point_in_time import csv_rows, load_sessions, utc_timestamp


@dataclass(frozen=True)
class ScheduledEvent:
    announced_for: datetime | None
    available_at: datetime


def _events(payload):
    events = defaultdict(list)
    columns = ("event_id", "symbol", "announces_at", "available_at")
    for line, row in csv_rows(payload, columns):
        try:
            event_id, symbol = row["event_id"].strip(), row["symbol"].strip().upper()
            if not event_id or not symbol:
                raise ValueError("Event ID and symbol are required")
            announces_at = row["announces_at"].strip()
            event = ScheduledEvent(utc_timestamp(announces_at) if announces_at else None,
                                   utc_timestamp(row["available_at"]))
            events[(symbol, event_id)].append(event)
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"Event CSV line {line}: {exc}") from exc
    if not events:
        raise ValueError("Event CSV contains no earnings schedules")
    for versions in events.values():
        versions.sort(key=lambda event: event.available_at)
        if any(first.available_at == second.available_at
               for first, second in zip(versions, versions[1:])):
            raise ValueError("Duplicate availability timestamp for the same earnings event")
    return events


def _session_marks(payload, sessions, max_age):
    closes = [session.closes_at for session in sessions]
    marks = {}
    seen = set()
    columns = ("symbol", "observed_at", "available_at", "annual_iv")
    for line, row in csv_rows(payload, columns):
        try:
            symbol = row["symbol"].strip().upper()
            observed, available = utc_timestamp(row["observed_at"]), utc_timestamp(row["available_at"])
            iv = float(row["annual_iv"])
            if not symbol or not isfinite(iv) or not 0 < iv <= 5:
                raise ValueError("A symbol and valid decimal annual IV are required")
            if observed > available:
                raise ValueError("IV cannot be available before it was observed")
            identifier = (symbol, observed, available)
            if identifier in seen:
                raise ValueError("Duplicate IV publication")
            seen.add(identifier)
            index = bisect_left(closes, observed)
            if index == len(closes) or not sessions[index].opens_at <= observed <= available <= closes[index]:
                continue
            if closes[index] - observed > max_age:
                continue
            key = (symbol, index)
            candidate = (observed, available, iv)
            if key not in marks or candidate[:2] > marks[key][:2]:
                marks[key] = candidate
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"IV CSV line {line}: {exc}") from exc
    return marks


def _entry_for_event(versions, closes, entry_sessions):
    for index, event in enumerate(versions):
        if event.announced_for is None or event.announced_for > closes[-1]:
            continue
        event_session = bisect_left(closes, event.announced_for)
        entry_at = event_session - entry_sessions
        if entry_at < 0 or event.available_at > closes[entry_at]:
            continue
        if index + 1 < len(versions) and versions[index + 1].available_at <= closes[entry_at]:
            continue
        return event, entry_at, event_session
    return None


def run_study(events_csv, iv_csv, sessions_csv, *, event_source, iv_source, iv_series,
              entry_sessions=10, exit_sessions=1, max_snapshot_age_minutes=30):
    if not all(value.strip() for value in (event_source, iv_source, iv_series)):
        raise ValueError("Event source, IV source and IV series definition are required")
    if (type(entry_sessions) is not int or type(exit_sessions) is not int
            or not 1 <= exit_sessions < entry_sessions <= 252):
        raise ValueError("Require 1 <= exit sessions < entry sessions <= 252")
    if type(max_snapshot_age_minutes) is not int or not 0 <= max_snapshot_age_minutes <= 1440:
        raise ValueError("Snapshot age must be between 0 and 1440 minutes")
    sessions = load_sessions(sessions_csv)
    closes = [session.closes_at for session in sessions]
    events = _events(events_csv)
    marks = _session_marks(iv_csv, sessions, timedelta(minutes=max_snapshot_age_minutes))
    observations = []
    for (symbol, event_id), versions in sorted(events.items()):
        row = {"symbol": symbol, "event_id": event_id}
        observations.append(row)
        entry = _entry_for_event(versions, closes, entry_sessions)
        if entry is None:
            row["status"] = "no_eligible_schedule_at_entry"
            continue
        event, entry_at, event_session = entry
        exit_at = event_session - exit_sessions
        entry_close, exit_close = closes[entry_at], closes[exit_at]
        row.update(scheduled_announcement=event.announced_for.isoformat(),
                   schedule_available_at=event.available_at.isoformat(),
                   entry_session_close=entry_close.isoformat(), exit_session_close=exit_close.isoformat())
        entry_mark = marks.get((symbol, entry_at))
        if entry_mark is None:
            row["status"] = "missing_entry_iv"
            continue
        row.update(entry_iv_observed_at=entry_mark[0].isoformat(),
                   entry_iv_available_at=entry_mark[1].isoformat(), entry_iv=entry_mark[2])
        changed = next((revision for revision in versions
                        if entry_close < revision.available_at <= exit_close
                        and revision.announced_for != event.announced_for), None)
        if changed:
            row.update(status="schedule_changed_before_exit",
                       schedule_change_available_at=changed.available_at.isoformat())
            continue
        exit_mark = marks.get((symbol, exit_at))
        if exit_mark is None:
            row["status"] = "missing_exit_iv"
            continue
        row.update(status="measured", exit_iv_observed_at=exit_mark[0].isoformat(),
                   exit_iv_available_at=exit_mark[1].isoformat(), exit_iv=exit_mark[2],
                   iv_change_points=(exit_mark[2] - entry_mark[2]) * 100)
    changes = [row["iv_change_points"] for row in observations if row["status"] == "measured"]
    return {
        "study": "pre-earnings-iv-expansion-v1",
        "event_source": event_source,
        "iv_source": iv_source,
        "iv_series": iv_series,
        "inputs": {name: sha256(payload).hexdigest() for name, payload in
                   (("events", events_csv), ("iv", iv_csv), ("sessions", sessions_csv))},
        "entry_sessions_before_event": entry_sessions,
        "exit_sessions_before_event": exit_sessions,
        "max_snapshot_age_minutes": max_snapshot_age_minutes,
        "coverage": dict(Counter(row["status"] for row in observations)),
        "median_iv_change_points": median(changes) if changes else None,
        "fraction_iv_increased": sum(change > 0 for change in changes) / len(changes) if changes else None,
        "observations": observations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("events", "iv", "sessions"):
        parser.add_argument(name, type=Path)
    for name in ("event-source", "iv-source", "iv-series"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--entry-sessions", type=int, default=10)
    parser.add_argument("--exit-sessions", type=int, default=1)
    parser.add_argument("--max-snapshot-age-minutes", type=int, default=30)
    args = parser.parse_args()
    try:
        result = run_study(args.events.read_bytes(), args.iv.read_bytes(), args.sessions.read_bytes(),
                           event_source=args.event_source, iv_source=args.iv_source,
                           iv_series=args.iv_series, entry_sessions=args.entry_sessions,
                           exit_sessions=args.exit_sessions)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
