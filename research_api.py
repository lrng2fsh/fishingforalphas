"""Versioned local HTTP interface for research and option valuation."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StrictInt, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from earnings_research import run_study as study_earnings
from exposure_research import run_exposure
from market_data import AssetClass, Instrument
from option_scenarios import DatedLeg, OptionScenario
from options_lab import ExpirationPayoff, OptionLeg
from orb import run_orb
from research import run_study as study_holdout


MAX_REQUEST_BYTES = 4 * 1024 * 1024
MAX_MOVING_AVERAGE_WORK = 50_000_000
CsvText = Annotated[str, StringConstraints(min_length=1, max_length=MAX_REQUEST_BYTES)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]

app = FastAPI(title="FishingForAlphas research API", version="1.0.0")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"])


@app.middleware("http")
async def control_request(request: Request, call_next):
    if request.method == "POST":
        length = request.headers.get("content-length")
        if length is None or request.headers.get("transfer-encoding") is not None:
            return JSONResponse({"detail": "A request length is required"}, status_code=411)
        if not length.isascii() or not length.isdecimal() or len(length) > 20:
            return JSONResponse({"detail": "Invalid content length"}, status_code=400)
        if int(length) > MAX_REQUEST_BYTES:
            return JSONResponse({"detail": "Request exceeds 4 MiB"}, status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def request_validation_error(_request, exc):
    errors = [{"loc": item["loc"], "type": item["type"], "msg": item["msg"]}
              for item in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CashStudyInput(Input):
    symbol: Label
    cash: FiniteFloat = Field(default=10000., gt=0)
    fee_bps: FiniteFloat = Field(default=5., ge=0, lt=10000)


class HoldoutInput(CashStudyInput):
    bars_csv: CsvText
    asset: Literal["equity", "crypto"]
    holdout_start: Label
    windows: list[Annotated[StrictInt, Field(ge=2, le=4096)]] = Field(min_length=1, max_length=40)


class OrbInput(CashStudyInput):
    bars_csv: CsvText
    sessions_csv: CsvText
    source: Label
    interval_minutes: StrictInt = Field(ge=1, le=1440)
    range_minutes: StrictInt = Field(ge=1, le=1440)


class EarningsInput(Input):
    events_csv: CsvText
    iv_csv: CsvText
    sessions_csv: CsvText
    event_source: Label
    iv_source: Label
    iv_series: Label
    entry_sessions: StrictInt = Field(default=10, ge=2, le=252)
    exit_sessions: StrictInt = Field(default=1, ge=1, le=251)
    max_snapshot_age_minutes: StrictInt = Field(default=30, ge=0, le=1440)


class OptionInput(Input):
    right: Literal["call", "put"]
    quantity: StrictInt = Field(ge=-1_000_000, le=1_000_000)
    strike: Decimal
    premium: Decimal

    def leg(self):
        return OptionLeg(self.right, self.quantity, self.strike, self.premium)


class PayoffInput(Input):
    legs: list[OptionInput] = Field(min_length=1, max_length=100)
    multiplier: StrictInt = Field(default=100, ge=1, le=1_000_000)
    fee_per_contract: Decimal = Decimal(0)


class DatedOptionInput(OptionInput):
    expiration: date
    volatility: FiniteFloat


class ScenarioInput(PayoffInput):
    legs: list[DatedOptionInput] = Field(min_length=1, max_length=100)
    valuation_date: date
    spot: FiniteFloat
    rate: FiniteFloat = 0.
    dividend_yield: FiniteFloat = 0.
    volatility_shift: FiniteFloat = 0.


def _evaluate(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/v1/research/holdout")
def holdout(request: HoldoutInput):
    row_estimate = 1 + request.bars_csv.count("\n") + request.bars_csv.count("\r")
    if row_estimate * sum(set(request.windows)) > MAX_MOVING_AVERAGE_WORK:
        raise HTTPException(status_code=422, detail="Holdout dataset and window grid exceed local work limit")
    instrument = Instrument(request.symbol, AssetClass(request.asset))
    return _evaluate(study_holdout, request.bars_csv.encode(), instrument,
                     request.holdout_start, request.windows, cash=request.cash,
                     fee_bps=request.fee_bps)


@app.post("/v1/research/orb")
def orb(request: OrbInput):
    return _evaluate(run_orb, request.bars_csv.encode(), request.sessions_csv.encode(),
                     symbol=request.symbol, source=request.source, interval_minutes=request.interval_minutes,
                     range_minutes=request.range_minutes, cash=request.cash, fee_bps=request.fee_bps)


@app.post("/v1/research/earnings-iv")
def earnings(request: EarningsInput):
    return _evaluate(study_earnings, request.events_csv.encode(), request.iv_csv.encode(),
                     request.sessions_csv.encode(), event_source=request.event_source,
                     iv_source=request.iv_source, iv_series=request.iv_series,
                     entry_sessions=request.entry_sessions, exit_sessions=request.exit_sessions,
                     max_snapshot_age_minutes=request.max_snapshot_age_minutes)


@app.post("/v1/options/expiration-payoff")
def expiration_payoff(request: PayoffInput):
    legs = [_evaluate(item.leg) for item in request.legs]
    position = _evaluate(ExpirationPayoff, legs, request.multiplier, request.fee_per_contract)
    return jsonable_encoder(position.summarize(), custom_encoder={Decimal: str})


@app.post("/v1/options/scenario")
def scenario(request: ScenarioInput):
    legs = [_evaluate(DatedLeg, _evaluate(item.leg), item.expiration, item.volatility)
            for item in request.legs]
    position = _evaluate(OptionScenario, legs, multiplier=request.multiplier,
                         fee_per_contract=request.fee_per_contract)
    return _evaluate(position.evaluate, request.valuation_date, request.spot, rate=request.rate,
                     dividend_yield=request.dividend_yield, volatility_shift=request.volatility_shift)



class ExposureInput(Input):
    chain_csv: CsvText
    underlying: Label
    source: Label
    as_of: Label
    spot: FiniteFloat
    positioning: Literal["calls-long-puts-short", "calls-short-puts-long"]
    expiry_limit: Label | None = None
    convergence_threshold: FiniteFloat | None = None


@app.post("/v1/options/exposure")
def exposure(request: ExposureInput):
    return _evaluate(run_exposure, request.chain_csv.encode(), underlying=request.underlying,
                     source=request.source, as_of=request.as_of, spot=request.spot,
                     positioning=request.positioning, expiry_limit=request.expiry_limit,
                     convergence_threshold=request.convergence_threshold)
