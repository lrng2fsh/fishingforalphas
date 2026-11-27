"""Exercise provider coverage and holdout routing using generated candles."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch

from workstation.workflows import crypto_holdout


class CoinbaseWorkflowTests(TestCase):
    def setUp(self):
        self.start = datetime(2025, 8, 1, tzinfo=timezone.utc)
        self.plan = {"symbol": "SOL-USD", "start": "2025-08-01", "end": "2025-09-01",
                     "holdout_start": "2025-08-25", "windows": [5, 10, 20], "fee_bps": 10}
        self.candles = [[int((self.start + timedelta(days=i)).timestamp()),
                         99 + i, 101 + i, 100 + i, 101 + i, 200] for i in range(32)]

    def test_out_of_range_candle_is_ignored_and_holdout_is_chronological(self):
        with patch("workstation.coinbase.urlopen",
                   return_value=BytesIO(json.dumps(self.candles[::-1]).encode())) as fetch:
            result = crypto_holdout(self.plan)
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
                crypto_holdout(self.plan)

    def test_candidate_validation_uses_only_training_winner(self):
        with patch("workstation.coinbase.urlopen",
                   return_value=BytesIO(json.dumps(self.candles).encode())):
            evidence = crypto_holdout(self.plan)["evidence"]
        summary = evidence["candidate_validation"]
        self.assertEqual(summary["candidate_count"], 3)
        self.assertEqual(summary["holdout_candidates_evaluated"], 1)
        self.assertAlmostEqual(summary["excess_return"], 0)
        self.assertFalse(summary["passed"])
        self.assertIn("did not outperform", summary["reasons"][0])

        candles = [row[:] for row in self.candles]
        for index, row in enumerate(candles[24:], start=24):
            price = 124 - 5 * (index - 24)
            row[1:5] = [price - 1, price + 1, price, price]
        with patch("workstation.coinbase.urlopen",
                   return_value=BytesIO(json.dumps(candles).encode())):
            changed = crypto_holdout(self.plan)["evidence"]
        self.assertEqual(changed["training_scores"], evidence["training_scores"])
        self.assertEqual(changed["selected_window"], evidence["selected_window"])
        self.assertTrue(changed["candidate_validation"]["passed"])
        self.assertGreater(changed["candidate_validation"]["excess_return"], 0)

    def test_candidate_without_fills_does_not_pass_on_cash_return(self):
        candles = [row[:] for row in self.candles]
        for index, row in enumerate(candles):
            price = 200 - index
            row[1:5] = [price - 1, price + 1, price, price]
        with patch("workstation.coinbase.urlopen",
                   return_value=BytesIO(json.dumps(candles).encode())):
            result = crypto_holdout(self.plan)["evidence"]["candidate_validation"]
        self.assertGreater(result["excess_return"], 0)
        self.assertFalse(result["passed"])
        self.assertIn("no holdout fills", result["reasons"][0])
