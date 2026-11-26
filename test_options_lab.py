from decimal import Decimal
import unittest

from options_lab import ExpirationPayoff, OptionLeg


class OptionsLabTests(unittest.TestCase):
    def test_long_call_with_fee(self):
        position = ExpirationPayoff((OptionLeg("call", 1, 100, 3),), fee_per_contract=".65")
        risk = position.summarize()
        self.assertEqual(risk["minimum_pnl"], Decimal("-300.65"))
        self.assertIsNone(risk["maximum_pnl"])
        self.assertEqual(risk["breakeven_prices"], [Decimal("103.0065")])
        self.assertEqual(position.pnl_at(110), Decimal("699.35"))

    def test_butterfly_has_two_breakevens_and_finite_bounds(self):
        position = ExpirationPayoff((OptionLeg("call", 1, 95, 7), OptionLeg("call", -2, 100, 4),
                                     OptionLeg("call", 1, 105, 2)))
        risk = position.summarize()
        self.assertEqual(risk["minimum_pnl"], -100)
        self.assertEqual(risk["maximum_pnl"], 400)
        self.assertEqual(risk["breakeven_prices"], [96, 104])
        self.assertEqual(risk["upper_tail_slope"], 0)

    def test_short_call_and_put_have_different_tail_risks(self):
        short_call = ExpirationPayoff((OptionLeg("call", -1, 100, 3),)).summarize()
        short_put = ExpirationPayoff((OptionLeg("put", -1, 100, 3),)).summarize()
        self.assertIsNone(short_call["minimum_pnl"])
        self.assertEqual(short_put["minimum_pnl"], -9700)
        self.assertEqual(short_put["breakeven_prices"], [97])

    def test_zero_payoff_intervals_and_boundary_breakeven(self):
        free_put = ExpirationPayoff((OptionLeg("put", 1, 100, 0),)).summarize()
        self.assertEqual(free_put["zero_pnl_intervals"], [(100, None)])
        self.assertEqual(free_put["breakeven_prices"], [])
        cash_at_zero = ExpirationPayoff((OptionLeg("put", 1, 100, 100),)).summarize()
        self.assertEqual(cash_at_zero["breakeven_prices"], [0])
        offset = ExpirationPayoff((OptionLeg("call", 1, 100, 3),
                                   OptionLeg("call", -1, 100, 3))).summarize()
        self.assertEqual(offset["zero_pnl_intervals"], [(0, None)])

    def test_rejects_invalid_legs_and_scenario_prices(self):
        for strike, premium in [(0, 1), (100, "nan"), (100, -1)]:
            with self.subTest(strike=strike, premium=premium), self.assertRaises(ValueError):
                OptionLeg("call", 1, strike, premium)
        with self.assertRaises(ValueError):
            OptionLeg("call", 1.5, 100, 1)
        position = ExpirationPayoff((OptionLeg("call", 1, 100, 1),))
        with self.assertRaises(ValueError):
            position.pnl_at(-1)
