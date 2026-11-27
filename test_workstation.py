import csv
from datetime import datetime, timedelta
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import test_earnings_research as earnings_fixture
from test_exposure_research import CUTOFF, HEADER, LATE, chain_row
from workstation.__main__ import Runs, Workstation
from workstation.workflows import normalize_theta


def sample(minutes):
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("timestamp", "open", "high", "low", "close"))
    start = datetime(2025, 8, 19, 9, 30)
    for minute in range(minutes):
        timestamp = start + timedelta(minutes=minute)
        price = 100 if minute < 15 else 102
        writer.writerow((timestamp.isoformat(), price, price, price, price))
    return output.getvalue().encode()


class WorkstationTests(TestCase):
    def test_incomplete_session_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "all 390 minutes"):
            normalize_theta(sample(389))

    def test_http_saved_run_lookup_beyond_recent_history(self):
        with TemporaryDirectory() as directory:
            db = Path(directory) / "runs.sqlite"
            original = {"id": f"{0:032x}", "result": {"evidence": [1, 2, 3]}}
            runs = Runs(db)
            runs.save(original)
            for index in range(1, 31):
                runs.save({"id": f"{index:032x}"})
            with Workstation(0, db, None) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                origin = f"http://127.0.0.1:{server.server_port}"
                try:
                    with urlopen(origin + "/runs", timeout=3) as response:
                        self.assertNotIn(original, json.load(response))
                    with urlopen(origin + "/runs/" + original["id"], timeout=3) as response:
                        self.assertEqual(json.load(response), original)
                    for target in ("/runs/unknown", "/runs/" + "f" * 32):
                        with self.assertRaises(HTTPError) as failure:
                            urlopen(origin + target, timeout=3)
                        with failure.exception as response:
                            self.assertEqual(response.code, 404)
                finally:
                    server.shutdown()
                    thread.join()

    def test_http_run_follow_up_and_options_history(self):
        with TemporaryDirectory() as directory:
            db = Path(directory) / "runs.sqlite"
            theta = Path(directory) / "ohlc.csv"
            theta.write_bytes(sample(391))
            planner = Mock(model="fixture-model")
            planner.propose.side_effect = [
                {"steps": [{"tool": "theta_orb", "arguments": {"range_minutes": 15, "fee_bps": 5}}]},
                {"steps": [
                    {"tool": "theta_orb", "arguments": {"range_minutes": 15, "fee_bps": 5}},
                    {"tool": "theta_orb", "arguments": {"range_minutes": 30, "fee_bps": 5}},
                    {"tool": "compare_values", "arguments": {
                        "metric": "Ending cash", "left_label": "15 minutes", "right_label": "30 minutes",
                        "left": {"step": 0, "path": ["evidence", "ending_cash"]},
                        "right": {"step": 1, "path": ["evidence", "ending_cash"]}}}]},
                {"steps": [{"tool": "expiration_payoff", "arguments": {
                    "legs": [["call", 1, "100", "4"], ["call", -1, "110", "1.50"]],
                    "multiplier": 100, "fee_per_contract": "0.65", "illustrative": True}}]},
                {"steps": [{"tool": "expiration_payoff", "arguments": {
                    "legs": [["put", 1, "100", "2"]], "multiplier": 100,
                    "fee_per_contract": "0.65", "illustrative": False}}]},
                {"steps": [{"tool": "unregistered", "arguments": {}}]},
            ]
            with Workstation(0, db, theta, planner) as server:
                thread = Thread(target=server.serve_forever)
                thread.start()
                self.addCleanup(thread.join)
                origin = f"http://127.0.0.1:{server.server_port}"

                def request_run(path, data):
                    request = Request(
                        origin + path, json.dumps(data).encode(),
                        {"Origin": origin, "Content-Type": "application/json"},
                    )
                    with urlopen(request, timeout=3) as response:
                        self.assertEqual(response.status, 201)
                        return json.load(response)

                def post(prompt, parent=None):
                    return request_run("/runs", {"prompt": prompt, "parent_id": parent})

                try:
                    with urlopen(origin, timeout=3) as response:
                        self.assertIn(b"Research workstation", response.read())
                    initial = post("Replay the ThetaData sample with a 15-minute ORB")
                    follow_up = post("How does that compare with waiting half an hour?", initial["id"])
                    options = post("Show an example options payoff", follow_up["id"])
                    custom = post("Payoff: buy 1 put 100 at 2")
                    exposure = request_run("/runs/exposure", {
                        "underlying": "FIXTURE", "source": "generated chain", "as_of": CUTOFF,
                        "spot": 100, "positioning": "calls-long-puts-short",
                        "convergence_threshold": 3, "chain_csv": HEADER +
                        chain_row("C1", "call", 100, 10) + chain_row("P1", "put", 102, 5) +
                        chain_row("LATE", "put", 90, 90, oi_at=LATE),
                    })
                    study = earnings_fixture.EarningsStudyTests
                    earnings = request_run("/runs/earnings", {
                        "events_csv": earnings_fixture.EVENTS + study.event,
                        "iv_csv": earnings_fixture.IV + study.iv,
                        "sessions_csv": study.schedules.decode(),
                        "event_source": "generated schedules", "iv_source": "generated IV",
                        "iv_series": "fixture IV", "entry_sessions": 3, "exit_sessions": 1,
                        "max_snapshot_age_minutes": 30,
                    })
                    with self.assertRaises(HTTPError) as failure:
                        post("Backtest NVDA on a different date", initial["id"])
                    self.assertEqual(failure.exception.code, 422)
                    failure.exception.close()
                finally:
                    server.shutdown()

            self.assertEqual(initial["result"]["steps"][0]["result"]["coverage"]["regular_minutes"], 390)
            self.assertEqual(initial["result"]["steps"][0]["result"]["evidence"]["trades"][0]["entry_price"], 102)
            self.assertEqual(follow_up["result"]["steps"][1]["plan"]["range_minutes"], 30)
            self.assertGreater(follow_up["result"]["steps"][2]["result"]["evidence"]["change"], 0)
            self.assertEqual(planner.propose.call_args_list[1].args[0]["prior_run"]["plan"], initial["plan"])
            self.assertEqual(follow_up["parent_id"], initial["id"])
            self.assertEqual(follow_up["result"]["steps"][1]["result"]["evidence"]["trades"], [])
            self.assertEqual(options["result"]["steps"][0]["result"]["evidence"]["maximum_pnl"], "748.70")
            self.assertEqual(custom["result"]["steps"][0]["result"]["evidence"]["minimum_pnl"], "-200.65")
            self.assertEqual(exposure["result"]["evidence"]["contract_count"], 2)
            self.assertTrue(exposure["result"]["evidence"]["within_convergence_threshold"])
            self.assertNotIn("chain_csv", exposure["plan"])
            self.assertEqual(earnings["result"]["evidence"]["coverage"], {"measured": 1})
            self.assertAlmostEqual(earnings["result"]["evidence"]["median_iv_change_points"], 10)
            self.assertNotIn("iv_csv", earnings["plan"])
            self.assertEqual([run["id"] for run in Runs(db).list()],
                             [earnings["id"], exposure["id"], custom["id"], options["id"], follow_up["id"], initial["id"]])

    def test_failed_step_blocks_only_its_dependents(self):
        from workstation.planner import run_research

        planner = Mock(model="fixture-model")
        planner.propose.return_value = {"steps": [
            {"tool": "theta_orb", "arguments": {"range_minutes": 15, "fee_bps": 5}},
            {"tool": "compare_values", "arguments": {
                "metric": "Cash", "left_label": "Initial", "right_label": "Final", "left": 10000,
                "right": {"step": 0, "path": ["evidence", "ending_cash"]}}},
            {"tool": "expiration_payoff", "arguments": {
                "legs": [["put", 1, "100", "2"]], "multiplier": 100,
                "fee_per_contract": "0.65", "illustrative": False}},
        ]}
        _, result = run_research(planner, "Compare cash and model a put", None,
                                 Path("/missing/ohlc.csv"), {})
        self.assertEqual(result["status"], "partial")
        self.assertEqual([step["status"] for step in result["steps"]],
                         ["failed", "blocked", "completed"])
        self.assertEqual(result["steps"][2]["result"]["evidence"]["minimum_pnl"],
                         Decimal("-200.65"))
