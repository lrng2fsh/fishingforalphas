from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from paper_ledger import initialize, journal, portfolio_snapshot, record_fill


class PaperLedgerTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.path = Path(root) / "portfolio.db"
        initialize(self.path, "1000.00")

    def fill(self, fill_id, side, quantity, price, fee="0", timestamp="2025-01-02T15:00:00Z"):
        return record_fill(self.path, fill_id=fill_id, filled_at=timestamp, symbol="test",
                           side=side, quantity=quantity, price=price, fee=fee)

    def test_multiple_lots_partial_exit_and_realized_pnl(self):
        self.fill("buy-a", "buy", 5, "10", "1")
        self.fill("buy-b", "buy", 5, "20", "1")
        first = self.fill("sell-a", "sell", 7, "25", "1")
        self.assertEqual(first["realized_fifo_pnl"], "82.60")
        result = journal(self.path)
        self.assertEqual(result["positions"],
                         [{"symbol": "TEST", "quantity": 3, "open_fifo_basis": "60.60"}])
        self.fill("sell-b", "sell", 3, "21", "1")
        result = journal(self.path)
        self.assertEqual(result["cash"], "1084.00")
        self.assertEqual(result["realized_fifo_pnl"], "84.00")
        self.assertEqual(result["positions"], [])

    def test_portfolio_reconciles_equity_after_partial_exit(self):
        self.fill("buy-a", "buy", 5, "10", "1")
        self.fill("buy-b", "buy", 5, "20", "1")
        self.fill("sell-a", "sell", 7, "25", "1")
        result = portfolio_snapshot(self.path, marked_at="2025-01-02T16:00:00Z",
                                    marks=[("test", "22")])
        self.assertEqual(result["equity"], "1088.00")
        self.assertEqual(result["market_value"], "66.00")
        self.assertEqual(result["realized_fifo_pnl"], "82.60")
        self.assertEqual(result["unrealized_fifo_pnl"], "5.40")
        self.assertEqual(result["total_pnl"], "88.00")
        self.assertEqual(result["missing_marks"], [])

    def test_portfolio_distinguishes_missing_and_zero_marks(self):
        self.fill("buy-a", "buy", 1, "10")
        record_fill(self.path, fill_id="buy-b", filled_at="2025-01-02T15:00:00Z",
                    symbol="OTHER", side="buy", quantity=1, price="20")
        result = portfolio_snapshot(self.path, marked_at="2025-01-02T15:00:00Z",
                                    marks=[("test", "0")])
        self.assertEqual(result["missing_marks"], ["OTHER"])
        self.assertIsNone(result["equity"])
        self.assertIsNone(result["total_pnl"])
        self.assertEqual(result["positions"][1]["unrealized_fifo_pnl"], "-10.00")
        with self.assertRaisesRegex(ValueError, "precedes the latest fill"):
            portfolio_snapshot(self.path, marked_at="2025-01-02T14:59:00Z")
        with self.assertRaisesRegex(ValueError, "Duplicate mark"):
            portfolio_snapshot(self.path, marked_at="2025-01-02T15:00:00Z",
                               marks=[("test", "0"), ("TEST", "10")])

    def test_idempotent_retry_and_conflict(self):
        initial = self.fill("retry", "buy", 2, "10.1000")
        result = self.fill("retry", "buy", 2, "10.10", timestamp="2025-01-02T10:00:00-05:00")
        self.assertEqual(initial, result)
        with self.assertRaisesRegex(ValueError, "different fill details"):
            self.fill("retry", "buy", 3, "10.10")
        self.assertEqual(len(journal(self.path)["fills"]), 1)

    def test_rejected_fill_rolls_back_cash_and_fifo_changes(self):
        self.fill("buy-a", "buy", 1, "999")
        before = journal(self.path)
        with self.assertRaisesRegex(ValueError, "available position"):
            self.fill("oversell", "sell", 2, "999")
        with self.assertRaisesRegex(ValueError, "cash"):
            self.fill("fee-fail", "sell", 1, "1", "4")
        with self.assertRaisesRegex(ValueError, "cash"):
            self.fill("buy-fail", "buy", 1, "2")
        self.assertEqual(before, journal(self.path))

    def test_writers_serialize_cash_checks(self):
        def attempt(identifier):
            try:
                return self.fill(identifier, "buy", 1, "600")["fill_id"]
            except ValueError as exc:
                self.assertIn("cash", str(exc))
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(attempt, ("a", "b")))
        self.assertEqual(sum(outcome is not None for outcome in outcomes), 1)
        self.assertEqual(journal(self.path)["cash"], "400.00")

    def test_precision_timestamp_and_reinitialization_checks(self):
        initialize(self.path, "1000")
        with self.assertRaisesRegex(ValueError, "different opening"):
            initialize(self.path, "900")
        self.fill("first", "buy", 1, "20")
        with self.assertRaisesRegex(ValueError, "chronological"):
            self.fill("backfill", "buy", 1, "20", timestamp="2025-01-01T15:00:00Z")
        with self.assertRaisesRegex(ValueError, "precision"):
            self.fill("too-precise", "buy", 1, "20.00001")
        self.assertEqual(len(journal(self.path)["fills"]), 1)
