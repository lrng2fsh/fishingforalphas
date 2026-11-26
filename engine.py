"""Single-instrument, long-only reference backtest. No leverage or derivatives."""
from math import isfinite

def backtest(bars, window=3, cash=10000., fee_bps=5., *, warmup=0):
    if not isinstance(window, int) or window < 2 or not isfinite(cash) or cash <= 0 or not isfinite(fee_bps) or not 0 <= fee_bps < 10000:
        raise ValueError("Invalid parameters")
    bars = list(bars)
    if type(warmup) is not int or not 0 <= warmup < len(bars):
        raise ValueError("Invalid warmup length")
    if len(bars) <= window:
        raise ValueError("Insufficient history")
    dates = [b["date"] for b in bars]
    if dates != sorted(set(dates)):
        raise ValueError("Dates must be unique and increasing")
    for b in bars:
        if any(not isfinite(b[k]) or b[k] <= 0 for k in ("open", "close")):
            raise ValueError("Invalid price")
    initial = cash
    units = 0.
    rate = fee_bps / 10000
    closes = []
    trades, equity = [], []
    peak = cash
    drawdown = 0.
    for index, b in enumerate(bars):
        if index < warmup:
            closes.append(b["close"])
            continue
        # Signal uses only completed prior bars; fill at next open.
        if len(closes) >= window:
            average = sum(closes[-window:]) / window
            if not isfinite(average):
                raise ValueError("Moving average exceeds the supported numeric range")
            long = closes[-1] > average
            price = b["open"]
            if long and not units:
                units = cash / price / (1 + rate)
                if not isfinite(units) or units <= 0:
                    raise ValueError("Position size exceeds the supported numeric range")
                cash = 0.
                trades.append((b["date"], "BUY", price))
            elif not long and units:
                cash = units * price * (1 - rate)
                units = 0.
                trades.append((b["date"], "SELL", price))
        closes.append(b["close"])
        value = cash + units * b["close"]
        if not isfinite(value):
            raise ValueError("Equity exceeds the supported numeric range")
        peak = max(peak, value)
        drawdown = max(drawdown, 1 - value / peak)
        equity.append({"date": b["date"], "equity": value})
    total_return = equity[-1]["equity"] / initial - 1
    if not isfinite(total_return):
        raise ValueError("Return exceeds the supported numeric range")
    return {"equity": equity, "trades": trades,
            "return": total_return,
            "max_drawdown": drawdown, "open_units": units}
