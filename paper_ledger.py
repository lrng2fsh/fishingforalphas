"""Local USD paper-fill ledger with whole-share equity positions and FIFO cost basis."""
import argparse
from contextlib import closing
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
import json
from pathlib import Path
import re
import sqlite3

from point_in_time import utc_timestamp


CENT = Decimal("0.01")
MAX_CENTS = 10**15
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.\-/]{0,31}\Z")


def _decimal(value, field, minimum, maximum, precision):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or not minimum <= number <= maximum:
            raise ValueError(f"Invalid {field}")
        rounded = number.quantize(precision)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid {field}") from exc
    if rounded != number:
        raise ValueError(f"{field} exceeds supported decimal precision")
    return rounded


def _amount(cents):
    return f"{Decimal(cents) / 100:.2f}"


def _connect(path, *, create=False):
    if not create and not Path(path).is_file():
        raise ValueError("Initialize the paper ledger first")
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(path, initial_cash):
    cents = int(_decimal(initial_cash, "initial cash", CENT, MAX_CENTS // 100, CENT) * 100)
    with closing(_connect(path, create=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS paper_account (
            account_id INTEGER PRIMARY KEY CHECK (account_id = 1),
            starting_cents INTEGER NOT NULL,
            cash_cents INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS paper_fills (
            ordinal INTEGER PRIMARY KEY,
            fill_id TEXT NOT NULL UNIQUE,
            filled_at TEXT NOT NULL,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            price TEXT NOT NULL,
            fee_cents INTEGER NOT NULL,
            cash_after_cents INTEGER NOT NULL,
            realized_cents INTEGER
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS paper_lots (
            opened_by INTEGER PRIMARY KEY REFERENCES paper_fills(ordinal),
            symbol TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            basis_cents INTEGER NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS paper_lots_symbol ON paper_lots(symbol, opened_by)")
        row = db.execute("SELECT starting_cents FROM paper_account WHERE account_id = 1").fetchone()
        if row is None:
            db.execute("INSERT INTO paper_account VALUES (1, ?, ?)", (cents, cents))
        elif row["starting_cents"] != cents:
            raise ValueError("Ledger already initialized with a different opening balance")


def _account(db):
    try:
        row = db.execute("SELECT * FROM paper_account WHERE account_id = 1").fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        raise ValueError("Initialize the paper ledger first") from exc
    if row is None:
        raise ValueError("Initialize the paper ledger first")
    return row


def _fill_record(row):
    return {
        "fill_id": row["fill_id"],
        "filled_at": row["filled_at"],
        "symbol": row["symbol"],
        "side": row["side"],
        "quantity": row["quantity"],
        "price": row["price"],
        "fee": _amount(row["fee_cents"]),
        "cash_after": _amount(row["cash_after_cents"]),
        "realized_fifo_pnl": (_amount(row["realized_cents"])
                              if row["realized_cents"] is not None else None),
    }


def _consume_fifo(db, symbol, quantity):
    lots = db.execute("SELECT * FROM paper_lots WHERE symbol = ? ORDER BY opened_by",
                      (symbol,)).fetchall()
    if sum(lot["quantity"] for lot in lots) < quantity:
        raise ValueError("Paper sell exceeds the available position")
    remaining, basis = quantity, 0
    for lot in lots:
        consumed = min(remaining, lot["quantity"])
        if consumed == lot["quantity"]:
            basis += lot["basis_cents"]
            db.execute("DELETE FROM paper_lots WHERE opened_by = ?", (lot["opened_by"],))
        else:
            # Allocate realized basis to the partial sale in cents and retain the remainder.
            allocated = int((Decimal(lot["basis_cents"]) * consumed /
                             lot["quantity"]).to_integral_value(rounding=ROUND_HALF_EVEN))
            basis += allocated
            db.execute("UPDATE paper_lots SET quantity = ?, basis_cents = ? WHERE opened_by = ?",
                       (lot["quantity"] - consumed, lot["basis_cents"] - allocated, lot["opened_by"]))
        remaining -= consumed
        if remaining == 0:
            break
    return basis


def record_fill(path, *, fill_id, filled_at, symbol, side, quantity, price, fee=0):
    fill_id = fill_id.strip()
    symbol = symbol.strip().upper()
    if not 1 <= len(fill_id) <= 120 or not SYMBOL.fullmatch(symbol):
        raise ValueError("A fill ID and valid equity symbol are required")
    if side not in ("buy", "sell") or type(quantity) is not int or not 1 <= quantity <= 10**6:
        raise ValueError("Use buy or sell and a positive whole-share quantity")
    timestamp = utc_timestamp(filled_at).isoformat(timespec="microseconds")
    unit_price = _decimal(price, "price", Decimal("0.0001"), 10**7, Decimal("0.0001"))
    fee_cents = int(_decimal(fee, "fee", 0, 10**7, CENT) * 100)
    gross_cents = int((unit_price * quantity * 100).to_integral_value(rounding=ROUND_HALF_EVEN))
    if not 0 < gross_cents <= MAX_CENTS:
        raise ValueError("Fill amount is outside the supported range")
    fields = (fill_id, timestamp, symbol, side, quantity, str(unit_price), fee_cents)
    with closing(_connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        account = _account(db)
        prior = db.execute("SELECT * FROM paper_fills WHERE fill_id = ?", (fill_id,)).fetchone()
        if prior is not None:
            original = tuple(prior[field] for field in
                             ("fill_id", "filled_at", "symbol", "side", "quantity", "price", "fee_cents"))
            if original != fields:
                raise ValueError("Fill ID is already assigned to different fill details")
            return _fill_record(prior)
        last = db.execute("SELECT filled_at FROM paper_fills ORDER BY ordinal DESC LIMIT 1").fetchone()
        if last is not None and timestamp < last["filled_at"]:
            raise ValueError("Record new fills in chronological order")
        cash = account["cash_cents"]
        if side == "buy":
            cash -= gross_cents + fee_cents
            realized = None
        else:
            cash += gross_cents - fee_cents
            realized = gross_cents - fee_cents - _consume_fifo(db, symbol, quantity)
        if not 0 <= cash <= MAX_CENTS:
            raise ValueError("Fill exceeds available paper cash or balance limits")
        cursor = db.execute("""INSERT INTO paper_fills (
            fill_id, filled_at, symbol, side, quantity, price, fee_cents, cash_after_cents, realized_cents
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (*fields, cash, realized))
        if side == "buy":
            db.execute("INSERT INTO paper_lots VALUES (?, ?, ?, ?)",
                       (cursor.lastrowid, symbol, quantity, gross_cents + fee_cents))
        db.execute("UPDATE paper_account SET cash_cents = ? WHERE account_id = 1", (cash,))
        row = db.execute("SELECT * FROM paper_fills WHERE ordinal = ?", (cursor.lastrowid,)).fetchone()
        return _fill_record(row)


def _open_positions(db):
    return db.execute("""SELECT symbol, SUM(quantity) AS quantity,
        SUM(basis_cents) AS basis_cents FROM paper_lots GROUP BY symbol ORDER BY symbol""")


def journal(path):
    with closing(_connect(path)) as db, db:
        db.execute("BEGIN")
        account = _account(db)
        fills = [_fill_record(row) for row in db.execute("SELECT * FROM paper_fills ORDER BY ordinal")]
        positions = [{"symbol": row["symbol"], "quantity": row["quantity"],
                      "open_fifo_basis": _amount(row["basis_cents"])}
                     for row in _open_positions(db)]
        realized = sum((Decimal(fill["realized_fifo_pnl"]) for fill in fills
                        if fill["realized_fifo_pnl"] is not None), Decimal(0))
        return {"currency": "USD", "mode": "paper-manual", "initial_cash": _amount(account["starting_cents"]),
                "cash": _amount(account["cash_cents"]), "realized_fifo_pnl": f"{realized:.2f}",
                "positions": positions, "fills": fills}


def portfolio_snapshot(path, *, marked_at, marks=()):
    """Value current positions with a set of contemporaneous manual USD marks."""
    timestamp = utc_timestamp(marked_at).isoformat(timespec="microseconds")
    prices = {}
    for symbol, price in marks:
        symbol = symbol.strip().upper()
        if not SYMBOL.fullmatch(symbol):
            raise ValueError("A valid equity symbol is required for each mark")
        if symbol in prices:
            raise ValueError(f"Duplicate mark for {symbol}")
        prices[symbol] = _decimal(price, "mark price", 0, 10**7, Decimal("0.0001"))

    with closing(_connect(path)) as db, db:
        db.execute("BEGIN")
        account = _account(db)
        last = db.execute("SELECT filled_at FROM paper_fills ORDER BY ordinal DESC LIMIT 1").fetchone()
        if last is not None and timestamp < last["filled_at"]:
            raise ValueError("Mark timestamp precedes the latest fill")
        rows = list(_open_positions(db))
        realized = sum(row[0] for row in db.execute(
            "SELECT realized_cents FROM paper_fills WHERE realized_cents IS NOT NULL"
        ))

    positions = []
    missing = []
    market_value = 0
    unrealized = 0
    for row in rows:
        symbol = row["symbol"]
        price = prices.get(symbol)
        position = {"symbol": symbol, "quantity": row["quantity"],
                    "open_fifo_basis": _amount(row["basis_cents"]),
                    "mark_price": None, "market_value": None, "unrealized_fifo_pnl": None}
        if price is None:
            missing.append(symbol)
        else:
            value = int((price * row["quantity"] * 100).to_integral_value(rounding=ROUND_HALF_EVEN))
            pnl = value - row["basis_cents"]
            market_value += value
            unrealized += pnl
            position.update(mark_price=str(price), market_value=_amount(value),
                            unrealized_fifo_pnl=_amount(pnl))
        positions.append(position)

    cash = account["cash_cents"]
    return {
        "currency": "USD",
        "mode": "paper-manual",
        "marked_at": timestamp,
        "initial_cash": _amount(account["starting_cents"]),
        "cash": _amount(cash),
        "realized_fifo_pnl": _amount(realized),
        "market_value": None if missing else _amount(market_value),
        "unrealized_fifo_pnl": None if missing else _amount(unrealized),
        "equity": None if missing else _amount(cash + market_value),
        "total_pnl": None if missing else _amount(realized + unrealized),
        "missing_marks": missing,
        "positions": positions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--cash", required=True)
    fill = commands.add_parser("fill")
    for field in ("id", "time", "symbol", "price"):
        fill.add_argument(f"--{field}", required=True)
    fill.add_argument("--side", choices=("buy", "sell"), required=True)
    fill.add_argument("--quantity", type=int, required=True)
    fill.add_argument("--fee", default="0")
    commands.add_parser("journal")
    valuation = commands.add_parser("portfolio", help="Value open positions using manual marks")
    valuation.add_argument("--time", required=True)
    valuation.add_argument("--mark", action="append", nargs=2, metavar=("SYMBOL", "PRICE"), default=[])
    args = parser.parse_args()
    try:
        if args.command == "init":
            initialize(args.database, args.cash)
            result = journal(args.database)
        elif args.command == "fill":
            result = record_fill(args.database, fill_id=args.id, filled_at=args.time,
                                 symbol=args.symbol, side=args.side, quantity=args.quantity,
                                 price=args.price, fee=args.fee)
        elif args.command == "portfolio":
            result = portfolio_snapshot(args.database, marked_at=args.time, marks=args.mark)
        else:
            result = journal(args.database)
        print(json.dumps(result, indent=2))
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
