import unittest
from engine import backtest

class EngineTests(unittest.TestCase):
    def test_next_open(self):
        bars = [{"date": str(i), "open": p, "close": p}
                for i,p in enumerate([10,12,15,9])]
        result = backtest(bars, window=2, fee_bps=0)
        self.assertEqual(result["trades"][0], ("2","BUY",15))
        self.assertAlmostEqual(result["return"], -.4)
    def test_flat(self):
        bars = [{"date": str(i), "open": 10, "close": 10} for i in range(5)]
        self.assertEqual(backtest(bars)["return"], 0)
    def test_bad_dates(self):
        with self.assertRaises(ValueError):
            backtest([{"date":"1","open":10,"close":10}]*5, window=2)

if __name__ == "__main__":
    unittest.main()
