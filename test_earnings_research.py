from datetime import date, timedelta
import unittest

from earnings_research import run_study


EVENTS = "event_id,symbol,announces_at,available_at\n"
IV = "symbol,observed_at,available_at,annual_iv\n"
SESSIONS = "opens_at,closes_at\n"


class EarningsStudyTests(unittest.TestCase):
    days = [date(2025, 1, 6) + timedelta(days=offset)
            for offset in (0, 1, 2, 3, 4, 7, 8, 9)]
    schedules = (SESSIONS + "".join(f"{day}T14:30:00Z,{day}T21:00:00Z\n" for day in days)).encode()
    event = "report,TEST,2025-01-10T22:00:00Z,2025-01-02T12:00:00Z\n"
    iv = ("TEST,2025-01-08T20:58:00Z,2025-01-08T20:59:00Z,0.25\n"
          "TEST,2025-01-10T20:58:00Z,2025-01-10T20:59:00Z,0.35\n")

    def study(self, events, iv):
        return run_study((EVENTS + events).encode(), (IV + iv).encode(), self.schedules,
                         event_source="synthetic events", iv_source="synthetic IV",
                         iv_series="fixed-series fixture", entry_sessions=3, exit_sessions=1)

    def test_post_market_announcement_and_point_in_time_cutoffs(self):
        late = "TEST,2025-01-08T20:58:00Z,2025-01-08T21:01:00Z,0.80\n"
        timely = "TEST,2025-01-08T20:58:00Z,2025-01-08T21:00:00Z,0.30\n"
        result = self.study(self.event, self.iv + timely + late)
        event = result["observations"][0]
        self.assertEqual(event["entry_session_close"], "2025-01-08T21:00:00+00:00")
        self.assertEqual(event["exit_session_close"], "2025-01-10T21:00:00+00:00")
        self.assertAlmostEqual(result["median_iv_change_points"], 5)
        self.assertEqual(result["coverage"], {"measured": 1})

    def test_schedule_announced_after_entry_is_not_used(self):
        event = self.event.replace("2025-01-02T12:00:00Z", "2025-01-08T21:00:01Z")
        result = self.study(event, self.iv)
        self.assertEqual(result["coverage"], {"no_eligible_schedule_at_entry": 1})
        self.assertIsNone(result["median_iv_change_points"])

    def test_revised_schedule_before_entry_and_cancellation_after(self):
        revision = "report,TEST,2025-01-13T13:00:00Z,2025-01-08T20:30:00Z\n"
        revised = self.study(self.event + revision, self.iv)
        self.assertEqual(revised["observations"][0]["scheduled_announcement"],
                         "2025-01-13T13:00:00+00:00")
        cancelled = self.study(self.event + revision + "report,TEST,,2025-01-09T16:00:00Z\n",
                               self.iv)
        self.assertEqual(cancelled["coverage"], {"schedule_changed_before_exit": 1})

    def test_missing_exit_is_reported_and_not_filled_from_another_session(self):
        partial = self.iv.splitlines()[0] + "\nTEST,2025-01-09T20:59:00Z,2025-01-09T20:59:00Z,0.35\n"
        result = self.study(self.event, partial)
        self.assertEqual(result["coverage"], {"missing_exit_iv": 1})
        self.assertIsNone(result["fraction_iv_increased"])

    def test_post_exit_revision_cannot_modify_measurement(self):
        correction = "report,TEST,2025-01-14T22:00:00Z,2025-01-10T21:00:01Z\n"
        self.assertEqual(self.study(self.event, self.iv)["observations"],
                         self.study(self.event + correction, self.iv)["observations"])

    def test_duplicate_publication_and_time_travel_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate IV publication"):
            self.study(self.event, self.iv * 2)
        with self.assertRaisesRegex(ValueError, "before it was observed"):
            self.study(self.event, self.iv.replace("20:59:00Z", "20:57:00Z"))

    def test_stale_same_session_snapshot_does_not_become_a_close_mark(self):
        stale = self.iv.replace("2025-01-10T20:58:00Z", "2025-01-10T20:29:00Z")
        result = self.study(self.event, stale)
        self.assertEqual(result["coverage"], {"missing_exit_iv": 1})
