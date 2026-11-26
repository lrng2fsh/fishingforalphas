"""European cash-settled multi-expiry option scenarios."""
from dataclasses import dataclass
from datetime import date
from math import exp, isfinite, sqrt

from options_lab import ExpirationPayoff, OptionLeg


@dataclass(frozen=True)
class DatedLeg:
    leg: OptionLeg
    expiration: date
    volatility: float

    def __post_init__(self):
        if not isinstance(self.leg, OptionLeg) or type(self.expiration) is not date:
            raise ValueError("Each option leg requires a calendar expiration")
        if not isfinite(self.volatility) or not 0.0001 <= self.volatility <= 5:
            raise ValueError("Annual volatility must be between 0.01% and 500%")


class OptionScenario:
    def __init__(self, legs, *, multiplier=100, fee_per_contract=0):
        self.legs = tuple(legs)
        if not all(isinstance(item, DatedLeg) for item in self.legs):
            raise ValueError("Each scenario leg requires an expiration and volatility")
        self.position = ExpirationPayoff(tuple(item.leg for item in self.legs),
                                         multiplier, fee_per_contract)
        self.first_expiration = min(item.expiration for item in self.legs)

    def evaluate(self, valuation_date, spot, *, rate=0., dividend_yield=0., volatility_shift=0.):
        """Value an entire position on or before its first expiration."""
        if type(valuation_date) is not date or valuation_date > self.first_expiration:
            raise ValueError("Valuation date must be on or before the first expiration")
        if not isfinite(spot) or not 0.000001 <= spot <= 10**12:
            raise ValueError("Spot must be positive and within the supported range")
        if not isfinite(rate) or not -0.2 <= rate <= 1:
            raise ValueError("Interest rate must be between -20% and 100%")
        if not isfinite(dividend_yield) or not 0 <= dividend_yield <= 1:
            raise ValueError("Dividend yield must be between 0% and 100%")
        if not isfinite(volatility_shift) or not -5 <= volatility_shift <= 5:
            raise ValueError("Volatility shift is outside the supported range")
        import QuantLib as ql

        values = []
        greek_names = ("delta", "gamma", "theta_per_day", "vega_per_point")
        for item in self.legs:
            leg = item.leg
            years = (item.expiration - valuation_date).days / 365
            if years > 30:
                raise ValueError("Scenario maturity cannot exceed 30 years")
            shares = leg.quantity * self.position.multiplier
            strike = float(leg.strike)
            if years == 0:
                intrinsic = spot - strike if leg.right == "call" else strike - spot
                values.append({"value": shares * max(0., intrinsic), **dict.fromkeys(greek_names)})
                continue
            volatility = item.volatility + volatility_shift
            if not 0.0001 <= volatility <= 5:
                raise ValueError("Shocked annual volatility must be between 0.01% and 500%")
            payoff = ql.PlainVanillaPayoff(ql.Option.Call if leg.right == "call" else ql.Option.Put,
                                           strike)
            forward = spot * exp((rate - dividend_yield) * years)
            calculator = ql.BlackCalculator(payoff, forward, volatility * sqrt(years),
                                            exp(-rate * years))
            values.append({
                "value": shares * calculator.value(),
                "delta": shares * calculator.delta(spot),
                "gamma": shares * calculator.gamma(spot),
                "theta_per_day": shares * calculator.thetaPerDay(spot, years),
                "vega_per_point": shares * calculator.vega(years) / 100,
            })
        mark = sum(row["value"] for row in values)
        greeks = {name: None if valuation_date == self.first_expiration else
                  sum(row[name] for row in values) for name in greek_names}
        return {
            "valuation_date": valuation_date.isoformat(),
            "spot": spot,
            "rate": rate,
            "dividend_yield": dividend_yield,
            "volatility_shift": volatility_shift,
            "entry_cash_flow": float(self.position.entry_cash_flow),
            "mark": mark,
            "pnl": mark + float(self.position.entry_cash_flow),
            "greeks": greeks,
            "leg_values": values,
        }
