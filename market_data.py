"""Provider-independent cash instrument bar contract."""
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from math import isfinite
from typing import Protocol, Iterable

class AssetClass(str, Enum):
    EQUITY = "equity"
    CRYPTO = "crypto"
    FUTURE = "future"
    OPTION = "option"

@dataclass(frozen=True)
class Instrument:
    symbol: str
    asset_class: AssetClass
    currency: str = "USD"

@dataclass(frozen=True)
class Bar:
    timestamp: datetime
    open: float
    close: float
    def __post_init__(self):
        if self.timestamp.utcoffset() is None:
            raise ValueError("Timezone required")
        if any(not isfinite(p) or p <= 0 for p in (self.open, self.close)):
            raise ValueError("Invalid cash instrument price")

class MarketDataProvider(Protocol):
    def bars(self, instrument: Instrument, start: datetime, end: datetime) -> Iterable[Bar]: ...

def cash_records(instrument: Instrument, bars: Iterable[Bar]):
    if instrument.asset_class not in (AssetClass.EQUITY, AssetClass.CRYPTO):
        raise NotImplementedError("Derivative execution semantics not implemented")
    result = []
    for bar in bars:
        result.append({"date": bar.timestamp.astimezone(timezone.utc).isoformat(),
                       "open": bar.open, "close": bar.close})
    return result
