"""Verify saved research-window checks at the workstation and SQLite boundaries."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen
from uuid import uuid4

from test_workstation_model import serving
from workstation.__main__ import Runs, Workstation, encode
from workstation.workflows import crypto_holdout


class HoldoutHistoryTests(TestCase):
    def setUp(self):
        self.db = Path(self.enterContext(TemporaryDirectory())) / "research.sqlite"
        start = datetime(2025, 8, 1, tzinfo=timezone.utc)
        self.candles = [[int((start + timedelta(days=i)).timestamp()), 95+i, 103+i, 100+i, 101+i, 250]
                        for i in range(45)]
        self.enterContext(patch("workstation.coinbase.urlopen", side_effect=lambda *a, **kw:
                                BytesIO(json.dumps(self.candles).encode())))
        self.args = {"symbol": "SOL-USD", "start": "2025-08-01", "end": "2025-09-01",
                     "holdout_start": "2025-08-25", "windows": [5, 10], "fee_bps": 10}

    def study(self, **changes):
        args = {**self.args, **changes}
        step = {"tool": "crypto_holdout", "plan": {"kind": "holdout", **args},
                "result": crypto_holdout(args), "status": "completed"}
        return {"id": uuid4().hex, "plan": {"kind": "research"}, "result": {"steps": [step]}}

    @staticmethod
    def history(run, index=0):
        return run["result"]["steps"][index]["result"]["evidence"]["evaluation_history"]

    def test_legacy_backfill_revised_data_and_restart(self):
        legacy = self.study()
        original = encode(legacy)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE runs (id TEXT PRIMARY KEY, payload BLOB NOT NULL)")
            db.execute("INSERT INTO runs VALUES (?, ?)", (legacy["id"], original))
            for _ in range(30):
                key = uuid4().hex
                db.execute("INSERT INTO runs VALUES (?, ?)", (key, encode({"id": key})))
        planner = Mock(model="fixture")
        args = {**self.args, "holdout_start": "2025-08-23", "end": "2025-09-03", "fee_bps": 25, "windows": [3, 5]}
        planner.propose.return_value = {"steps": [{"tool": "crypto_holdout", "arguments": args}]}
        self.candles[23][4] += 0.25
        with serving(Workstation(0, self.db, None, planner)) as origin:
            request = Request(origin + "/runs", json.dumps({"prompt": "Retest SOL at a higher fee."}).encode(),
                              {"Content-Type": "application/json", "Origin": origin})
            with urlopen(request, timeout=5) as response:
                self.assertEqual(response.status, 201)
                revised = json.load(response)
        self.assertIsNone(revised["parent_id"])
        report = self.history(revised)
        self.assertTrue(report["fresh_dates_required"])
        self.assertEqual(report["status"], "previously_inspected")
        self.assertEqual({(r["use"], r["start"], r["end_exclusive"]) for r in report["overlaps"]},
                         {("training", "2025-08-23", "2025-08-25"), ("holdout", "2025-08-25", "2025-09-01")})
        self.assertTrue(all((r["run_id"], r["step"]) == (legacy["id"], 1) for r in report["overlaps"]))
        reopened = Runs(self.db)
        self.assertEqual(reopened.get(revised["id"]), revised)
        self.assertEqual(reopened.get(legacy["id"]), json.loads(original))
        self.assertNotIn(legacy["id"], [r["id"] for r in reopened.list()])

    def test_shared_plan_end_exclusive_and_independent_symbols(self):
        runs = Runs(self.db)
        run = self.study()
        run["result"]["steps"].append(deepcopy(run["result"]["steps"][0]))
        saved = json.loads(runs.save(run))
        for index in range(2):
            review = self.history(saved, index)
            self.assertEqual(review["status"], "shared_in_plan")
            self.assertEqual([m["step"] for m in review["overlaps"]], [2-index])
        for args in ({"symbol": "ETH-USD"}, {"holdout_start": "2025-09-01", "end": "2025-09-04"}):
            next_run = json.loads(runs.save(self.study(**args)))
            self.assertEqual(self.history(next_run)["status"], "no_recorded_overlap")
            self.assertFalse(self.history(next_run)["fresh_dates_required"])

    def test_event_study_overlap_and_failed_steps(self):
        event = {"tool": "crypto_event_study", "plan": {"kind": "crypto_event", "symbol": "SOL-USD"},
                 "result": {"source": {"market": {"provider": "Coinbase Exchange"}},
                            "coverage": {"start": "2025-08-29", "end_exclusive": "2025-09-02"}}}
        failed = {"status": "failed", "plan": {"kind": "holdout"}}
        runs = Runs(self.db)
        old = {"id": uuid4().hex, "result": {"steps": [failed, event]}}
        runs.save(old)
        new = json.loads(runs.save(self.study()))
        self.assertEqual(self.history(new)["overlaps"], [{"run_id": old["id"], "step": 2, "use": "event_study",
                                                         "start": "2025-08-29", "end_exclusive": "2025-09-01"}])

    def test_benchmark_win_on_reused_dates_requires_fresh_evidence(self):
        for offset, candle in enumerate(self.candles[24:31]):
            price = 124 - 5 * offset
            candle[1:5] = [price - 1, price + 1, price, price]
        runs = Runs(self.db)
        prior_ids = set()
        for _ in range(7):
            prior = self.study()
            runs.save(prior)
            prior_ids.add(prior["id"])
        retest = json.loads(runs.save(self.study(fee_bps=25)))
        evidence = retest["result"]["steps"][0]["result"]["evidence"]
        self.assertTrue(evidence["candidate_validation"]["passed"])
        review = evidence["evaluation_history"]
        self.assertTrue(review["fresh_dates_required"])
        self.assertTrue(review["more_overlaps"])
        self.assertEqual(len(review["overlaps"]), 6)
        self.assertTrue(all(row["run_id"] in prior_ids for row in review["overlaps"]))

    def test_simultaneous_saves_and_failed_write_rollback(self):
        runs = Runs(self.db)
        broken = self.study()
        broken["unsupported"] = object()
        with self.assertRaises(TypeError):
            runs.save(broken)
        studies = [self.study(), self.study()]
        barrier = Barrier(2)
        def save(run):
            barrier.wait(timeout=5)
            return json.loads(runs.save(run))
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(save, studies))
        reports = [self.history(result) for result in results]
        self.assertEqual(sorted(x["status"] for x in reports), ["no_recorded_overlap", "previously_inspected"])
        first = next(run for run in results if not self.history(run)["fresh_dates_required"])
        later = next(report for report in reports if report["fresh_dates_required"])
        self.assertEqual([r["run_id"] for r in later["overlaps"]], [first["id"]])
