import unittest
from datetime import datetime, timezone
from market_data import AssetClass, Instrument, Bar, cash_records

class MarketDataTests(unittest.TestCase):
    def test_normalization(self):
        bar = Bar(datetime(2025, 1, 1, tzinfo=timezone.utc), 10, 11)
        self.assertEqual(cash_records(Instrument("SPY", AssetClass.EQUITY), [bar])[0]["close"], 11)
    def test_derivatives_rejected(self):
        with self.assertRaises(NotImplementedError):
            cash_records(Instrument("ES", AssetClass.FUTURE), [])
    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            Bar(datetime(2025, 1, 1), 10, 11)
