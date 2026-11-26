from datetime import date, timedelta
from importlib.util import find_spec
from io import StringIO
import unittest

from exchange_sessions import export_xnys
from point_in_time import load_sessions


@unittest.skipUnless(find_spec("exchange_calendars"), "optional calendar dependency")
class ExchangeSessionTests(unittest.TestCase):
    def test_thanksgiving_omitted_and_friday_closes_early(self):
        output = StringIO()
        export_xnys(date(2026, 11, 26), date(2026, 11, 30), output)
        friday, monday = load_sessions(output.getvalue().encode())
        self.assertEqual(friday.opens_at.isoformat(), "2026-11-27T14:30:00+00:00")
        self.assertEqual(friday.closes_at - friday.opens_at, timedelta(hours=3, minutes=30))
        self.assertEqual(monday.closes_at.isoformat(), "2026-11-30T21:00:00+00:00")

    def test_single_session_and_holiday_only_ranges(self):
        output = StringIO()
        export_xnys(date(2026, 11, 27), date(2026, 11, 27), output)
        self.assertEqual(len(load_sessions(output.getvalue().encode())), 1)
        with self.assertRaisesRegex(ValueError, "no XNYS sessions"):
            export_xnys(date(2026, 11, 26), date(2026, 11, 26), StringIO())
