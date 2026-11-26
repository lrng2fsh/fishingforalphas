"""Export a regular-session XNYS schedule for replay."""
import argparse
import csv
from datetime import date, timedelta
import sys


def export_xnys(start, end, output):
    """Write the inclusive date range as an ORB session CSV."""
    if start > end:
        raise ValueError("Start date must be on or before end date")
    import exchange_calendars

    # Padding keeps single-day and holiday-only requests valid in the calendar constructor.
    calendar = exchange_calendars.get_calendar(
        "XNYS", start=start - timedelta(days=7), end=end + timedelta(days=7)
    )
    schedule = calendar.schedule.loc[start.isoformat():end.isoformat()]
    if schedule.empty:
        raise ValueError("The requested range contains no XNYS sessions")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("opens_at", "closes_at"))
    for opens_at, closes_at in schedule[["open", "close"]].itertuples(index=False, name=None):
        writer.writerow((opens_at.isoformat(), closes_at.isoformat()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", type=date.fromisoformat)
    parser.add_argument("end", type=date.fromisoformat)
    args = parser.parse_args()
    try:
        export_xnys(args.start, args.end, sys.stdout)
    except ModuleNotFoundError as exc:
        if exc.name != "exchange_calendars":
            raise
        parser.error("Install the optional calendar with pip install -r requirements-calendar.txt")
    except (ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
