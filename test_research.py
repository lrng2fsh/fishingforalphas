import unittest

from market_data import AssetClass, Instrument
from research import load_csv, run_study


def fixture(closes, opens=None):
    if opens is None:
        opens = closes
    return ("date,open,close\n" + "".join(
        f"2025-01-{day:02},{opening},{close}\n"
        for day, (opening, close) in enumerate(zip(opens, closes), 1)
    )).encode()


class HoldoutTests(unittest.TestCase):
    instrument = Instrument("TEST", AssetClass.EQUITY)

    def test_holdout_prices_cannot_change_training_scores_or_selection(self):
        common = [10, 15, 12, 16, 14]
        opens = common + [15, 15]
        first = run_study(fixture(common + [15, 18], opens), self.instrument, "2025-01-06", [2, 3])
        second = run_study(fixture(common + [25, 8], opens), self.instrument, "2025-01-06", [2, 3])
        self.assertEqual(first["training_scores"], second["training_scores"])
        self.assertEqual(first["selected_window"], second["selected_window"])
        self.assertNotEqual(first["csv_sha256"], second["csv_sha256"])
        self.assertNotEqual(first["holdout"]["return"], second["holdout"]["return"])

    def test_first_holdout_fill_uses_training_signal_and_fresh_cash(self):
        payload = fixture([10, 11, 12, 13, 1], [10, 11, 12, 13, 20])
        result = run_study(payload, self.instrument, "2025-01-05", [2], fee_bps=100)
        holdout = result["holdout"]
        self.assertEqual(holdout["trades"], [("2025-01-05T00:00:00+00:00", "BUY", 20)])
        self.assertAlmostEqual(holdout["open_units"], 10000 / 20.2)
        self.assertEqual(len(holdout["equity"]), 1)

    def test_fee_sensitivity_freezes_selection_and_reports_unsupported_rate(self):
        payload = fixture([10, 11, 12, 13, 14, 15, 16])
        result = run_study(payload, self.instrument, "2025-01-06", [2, 3], fee_bps=100)
        free, requested, doubled = result["holdout_fee_sensitivity"]
        self.assertEqual([row["fee_bps_per_side"] for row in (free, requested, doubled)], [0, 100, 200])
        self.assertEqual(requested["return"], result["holdout"]["return"])
        self.assertGreater(free["return"], requested["return"])
        self.assertGreater(requested["return"], doubled["return"])
        expensive = run_study(payload, self.instrument, "2025-01-06", [2, 3], fee_bps=5000)
        self.assertIn("unavailable", expensive["holdout_fee_sensitivity"][-1])

    def test_ties_prefer_shortest_window(self):
        result = run_study(fixture([10] * 6), self.instrument, "2025-01-06", [4, 2, 2])
        self.assertEqual(result["selected_window"], 2)

    def test_insufficient_training_or_holdout(self):
        for cutoff in ("2025-01-03", "2025-01-07"):
            with self.subTest(cutoff=cutoff), self.assertRaisesRegex(ValueError, "training bars"):
                run_study(fixture([10] * 6), self.instrument, cutoff, [2])

    def test_csv_rejects_equivalent_times_and_missing_timezone(self):
        for row in ("2025-01-01T01:00:00+01:00,10,10", "2025-01-02T15:30:00,10,10"):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "line 3"):
                load_csv(f"date,open,close\n2025-01-01,10,10\n{row}\n".encode())

    def test_csv_rejects_nonfinite_prices_and_ragged_rows(self):
        for row in ("2025-01-01,nan,10", "2025-01-01,10", "2025-01-01,10,10,extra"):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "line 2"):
                load_csv(f"date,open,close\n{row}\n".encode())
