"""Exercise provider coverage and holdout routing using generated candles."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch

from workstation.workflows import execute, parse_prompt


class CoinbaseWorkflowTests(TestCase):
    def setUp(self):
        self.start = datetime(2025, 8, 1, tzinfo=timezone.utc)
        self.plan = parse_prompt("Test SOL-USD from 2025-08-01 to 2025-09-01 "
                                 "with holdout from 2025-08-25", None)
        self.candles = [[int((self.start + timedelta(days=i)).timestamp()),
                         99 + i, 101 + i, 100 + i, 101 + i, 200] for i in range(32)]

    def test_out_of_range_candle_is_ignored_and_holdout_is_chronological(self):
        with patch("workstation.coinbase.urlopen",
                   return_value=BytesIO(json.dumps(self.candles[::-1]).encode())) as fetch:
            result = execute(self.plan, None)
        self.assertIn("/products/SOL-USD/candles?", fetch.call_args.args[0].full_url)
        self.assertEqual(result["coverage"]["days"], 31)
        self.assertEqual(result["evidence"]["holdout_bar_count"], 7)
        self.assertEqual(result["evidence"]["training_bar_count"], 24)
        self.assertEqual(result["chart"][0][0], "2025-08-25T00:00:00+00:00")
        self.assertAlmostEqual(result["evidence"]["holdout_buy_and_hold_return"],
                               131 / 124 / 1.001 - 1)

    def test_missing_daily_candle_stops_study(self):
        with patch("workstation.coinbase.urlopen",
                   return_value=BytesIO(json.dumps(self.candles[1:]).encode())):
            with self.assertRaisesRegex(ValueError, "missing 1 UTC days, starting 2025-08-01"):
                execute(self.plan, None)
