import unittest
from datetime import datetime, timedelta

from orb import run_orb
from point_in_time import CsvBarHistory


HEADER = "opens_at,closes_at,available_at,open,high,low,close\n"


def session(opens_at, prices, *, late=()):
    start = datetime.fromisoformat(opens_at)
    step = timedelta(minutes=5)
    rows = []
    for index, (opening, high, close) in enumerate(prices):
        bar_open = start + index * step
        bar_close = bar_open + step
        available = bar_close + timedelta(seconds=int(index in late))
        rows.append(f"{bar_open.isoformat()},{bar_close.isoformat()},{available.isoformat()},"
                    f"{opening},{high},{min(opening, close)},{close}\n")
    return rows, f"{start.isoformat()},{(start + len(prices) * step).isoformat()}\n"


class OrbTests(unittest.TestCase):
    prices = [(100, 101, 100), (100, 105, 103), (106, 111, 108),
              (109, 112, 110), (120, 130, 100)]
    start = "2025-11-28T09:30:00-05:00"

    def run_rows(self, rows, schedules, fee_bps=0):
        return run_orb((HEADER + "".join(rows)).encode(),
                       ("opens_at,closes_at\n" + "".join(schedules)).encode(),
                       symbol="FIXTURE", source="synthetic unit fixture",
                       interval_minutes=5, range_minutes=5, fee_bps=fee_bps)

    def test_signal_uses_completed_bar_and_exits_at_last_scheduled_open(self):
        rows, schedule = session(self.start, self.prices)
        result = self.run_rows(rows, [schedule], fee_bps=100)
        self.assertEqual(len(result["trades"]), 1)
        trade = result["trades"][0]
        self.assertEqual(trade["entry_price"], 106)
        self.assertEqual(trade["exit_price"], 120)
        self.assertEqual(trade["exit_at"], "2025-11-28T14:50:00+00:00")
        units = 10000 / (106 * 1.01)
        self.assertAlmostEqual(result["ending_cash"], units * 120 * .99)
        self.assertAlmostEqual(trade["fees"], units * (106 + 120) * .01)

    def test_late_signal_can_only_be_replaced_by_next_timely_signal(self):
        rows, schedule = session(self.start, self.prices, late=(1,))
        result = self.run_rows(rows, [schedule])
        self.assertEqual(result["trades"][0]["entry_price"], 109)

    def test_late_opening_range_and_late_signals_prevent_entry(self):
        rows, schedule = session(self.start, self.prices, late=(1, 2))
        self.assertEqual(self.run_rows(rows, [schedule])["trades"], [])
        rows[0] = rows[0].replace("09:35:00-05:00,100", "09:46:00-05:00,100")
        self.assertEqual(self.run_rows(rows, [schedule])["ending_cash"], 10000)

    def test_late_revision_visible_only_after_publication_and_unused_by_replay(self):
        rows, schedule = session(self.start, self.prices)
        revision = rows[0].replace("09:35:00-05:00,100,101", "10:00:00-05:00,100,150")
        history = CsvBarHistory((HEADER + revision + "".join(rows)).encode())
        before = history.as_of(datetime.fromisoformat("2025-11-28T14:35:00Z"))
        after = history.as_of(datetime.fromisoformat("2025-11-28T15:00:00Z"))
        self.assertEqual([bar.high for bar in before], [101])
        self.assertEqual(after[0].high, 150)
        self.assertEqual(self.run_rows([revision, *rows], [schedule])["trades"][0]["entry_price"], 106)

    def test_missing_extra_and_duplicate_publications_are_rejected(self):
        rows, schedule = session(self.start, self.prices)
        for data, message in ((rows[1:], "Missing"), (rows + rows[:1], "Duplicate")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.run_rows(data, [schedule])
        outside, _ = session("2025-11-29T09:30:00-05:00", self.prices)
        with self.assertRaisesRegex(ValueError, "outside"):
            self.run_rows(rows + outside, [schedule])

    def test_distinct_session_durations_and_utc_offsets(self):
        morning, first = session("2025-10-31T09:30:00-04:00", self.prices[:-1])
        later, second = session(self.start, self.prices)
        result = self.run_rows(morning + later, [first, second])
        self.assertEqual([trade["exit_at"] for trade in result["trades"]],
                         ["2025-10-31T13:45:00+00:00", "2025-11-28T14:50:00+00:00"])

    def test_schedule_overlap_and_bar_time_travel_are_rejected(self):
        rows, schedule = session(self.start, self.prices)
        with self.assertRaisesRegex(ValueError, "non-overlapping"):
            self.run_rows(rows, [schedule, schedule])
        rows[0] = rows[0].replace("09:35:00-05:00,100", "09:34:00-05:00,100")
        with self.assertRaisesRegex(ValueError, "availability"):
            self.run_rows(rows, [schedule])
