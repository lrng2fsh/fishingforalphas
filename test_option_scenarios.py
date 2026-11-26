from datetime import date
from importlib.util import find_spec
import unittest

from option_scenarios import DatedLeg, OptionScenario
from options_lab import OptionLeg


@unittest.skipUnless(find_spec("QuantLib"), "QuantLib pricing dependency")
class OptionScenarioTests(unittest.TestCase):
    today = date(2025, 1, 1)
    expiry = date(2026, 1, 1)

    def test_standard_black_scholes_price_and_greeks(self):
        scenario = OptionScenario((DatedLeg(OptionLeg("call", 1, 100, 9), self.expiry, .20),),
                                  multiplier=1)
        result = scenario.evaluate(self.today, 100., rate=.05)
        self.assertAlmostEqual(result["mark"], 10.4505835722)
        self.assertAlmostEqual(result["pnl"], 1.4505835722)
        self.assertAlmostEqual(result["greeks"]["delta"], .6368306512)
        self.assertAlmostEqual(result["greeks"]["gamma"], .0187620173)
        self.assertAlmostEqual(result["greeks"]["vega_per_point"], .3752403469)
        self.assertLess(result["greeks"]["theta_per_day"], 0)

    def test_first_expiry_settles_and_later_option_keeps_time_value(self):
        near = DatedLeg(OptionLeg("put", -1, 105, 5), self.expiry, .25)
        far = DatedLeg(OptionLeg("put", 1, 100, 7), date(2026, 4, 1), .25)
        scenario = OptionScenario((near, far))
        regular = scenario.evaluate(self.expiry, 100.)
        shocked = scenario.evaluate(self.expiry, 100., volatility_shift=.1)
        self.assertEqual(regular["leg_values"][0]["value"], -500)
        self.assertGreater(regular["leg_values"][1]["value"], 0)
        self.assertGreater(shocked["pnl"], regular["pnl"])
        self.assertIsNone(regular["greeks"]["delta"])
        with self.assertRaisesRegex(ValueError, "first expiration"):
            scenario.evaluate(date(2026, 1, 2), 100.)

    def test_position_greeks_match_two_sided_valuation_changes(self):
        legs = (DatedLeg(OptionLeg("put", 2, 100, 5), self.expiry, .2),
                DatedLeg(OptionLeg("put", -1, 95, 8), date(2026, 4, 1), .3))
        scenario = OptionScenario(legs, fee_per_contract=1.25)
        central = scenario.evaluate(self.today, 101.)
        lower = scenario.evaluate(self.today, 100.999)
        upper = scenario.evaluate(self.today, 101.001)
        self.assertAlmostEqual(central["greeks"]["delta"],
                               (upper["pnl"] - lower["pnl"]) / .002, places=5)
        self.assertAlmostEqual(central["greeks"]["gamma"],
                               (upper["pnl"] - 2 * central["pnl"] + lower["pnl"]) / .000001,
                               places=5)
        self.assertEqual(central["entry_cash_flow"], -203.75)
        with self.assertRaisesRegex(ValueError, "Shocked annual volatility"):
            scenario.evaluate(self.today, 101., volatility_shift=-.21)
