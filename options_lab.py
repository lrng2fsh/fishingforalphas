"""Analyze expiration P/L for a single-underlying, single-expiry option position."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


ZERO = Decimal(0)


def _number(value, label, *, allow_zero=False):
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{label} must be a decimal number") from exc
    if not number.is_finite() or number < 0 or (number == 0 and not allow_zero):
        raise ValueError(f"Invalid {label}")
    # Keep scenario arithmetic and browser chart conversion in a supported range.
    if number > 10**12 or (number and number < Decimal("0.000001")):
        raise ValueError(f"{label} is outside the supported range")
    return number


@dataclass(frozen=True)
class OptionLeg:
    right: str
    quantity: int
    strike: Decimal
    premium: Decimal

    def __post_init__(self):
        if self.right not in ("call", "put"):
            raise ValueError("Option right must be call or put")
        if type(self.quantity) is not int or not 0 < abs(self.quantity) <= 1_000_000:
            raise ValueError("Quantity must be a signed nonzero whole number")
        object.__setattr__(self, "strike", _number(self.strike, "strike"))
        object.__setattr__(self, "premium", _number(self.premium, "premium", allow_zero=True))


@dataclass(frozen=True)
class ExpirationPayoff:
    legs: tuple[OptionLeg, ...]
    multiplier: int = 100
    fee_per_contract: Decimal = ZERO

    def __post_init__(self):
        legs = tuple(self.legs)
        if not 1 <= len(legs) <= 100 or not all(isinstance(leg, OptionLeg) for leg in legs):
            raise ValueError("Provide between 1 and 100 option legs")
        if type(self.multiplier) is not int or not 1 <= self.multiplier <= 1_000_000:
            raise ValueError("Multiplier must be a positive whole number")
        object.__setattr__(self, "legs", legs)
        object.__setattr__(self, "fee_per_contract",
                           _number(self.fee_per_contract, "fee", allow_zero=True))

    @property
    def entry_cash_flow(self):
        premiums = sum(leg.quantity * leg.premium for leg in self.legs)
        fees = sum(abs(leg.quantity) for leg in self.legs) * self.fee_per_contract
        return -premiums * self.multiplier - fees

    def pnl_at(self, price):
        try:
            price = Decimal(str(price))
        except InvalidOperation as exc:
            raise ValueError("Expiration price must be a decimal number") from exc
        if not price.is_finite() or not ZERO <= price <= 10**32:
            raise ValueError("Invalid expiration price")
        return self._pnl(price)

    def _pnl(self, price):
        cash_flow = self.entry_cash_flow
        for leg in self.legs:
            intrinsic = price - leg.strike if leg.right == "call" else leg.strike - price
            cash_flow += leg.quantity * self.multiplier * max(ZERO, intrinsic)
        return cash_flow

    def summarize(self):
        """Return extrema, isolated breakevens and flat zero-P/L intervals."""
        prices = [ZERO, *sorted({leg.strike for leg in self.legs})]
        points = [(price, self._pnl(price)) for price in prices]
        values = [pnl for _, pnl in points]
        tail_slope = self.multiplier * sum(leg.quantity for leg in self.legs if leg.right == "call")
        roots = {price for price, pnl in points if pnl == ZERO}
        intervals = []
        for (left, left_pnl), (right, right_pnl) in zip(points, points[1:]):
            if left_pnl == right_pnl == ZERO:
                _add_interval(intervals, left, right)
            elif left_pnl * right_pnl < ZERO:
                roots.add(left - left_pnl * (right - left) / (right_pnl - left_pnl))

        tail_start, tail_pnl = points[-1]
        if tail_slope == 0 and tail_pnl == ZERO:
            _add_interval(intervals, tail_start, None)
        elif tail_slope * tail_pnl < ZERO:
            roots.add(tail_start - tail_pnl / tail_slope)
        breakevens = sorted(price for price in roots if not any(
            start <= price and (end is None or price <= end) for start, end in intervals
        ))
        return {
            "entry_cash_flow": self.entry_cash_flow,
            "maximum_pnl": None if tail_slope > 0 else max(values),
            "minimum_pnl": None if tail_slope < 0 else min(values),
            "breakeven_prices": breakevens,
            "zero_pnl_intervals": intervals,
            "payoff_vertices": points,
            "upper_tail_slope": tail_slope,
        }


def _add_interval(intervals, left, right):
    if intervals and intervals[-1][1] == left:
        intervals[-1] = (intervals[-1][0], right)
    else:
        intervals.append((left, right))
