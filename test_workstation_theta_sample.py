"""Replay the original ThetaData STOCK/ohlc.csv through the local research API.

Run with FFA_THETA_ACCEPTANCE_CSV=/path/to/STOCK/ohlc.csv python -m unittest
test_workstation_theta_sample (on one line). The vendor CSV is supplied locally.
A loopback provider fixture verifies the planning protocol without a paid model.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from os import getenv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from urllib.request import Request, urlopen

from test_workstation_model import serving
from workstation.__main__ import Workstation
from workstation.planner import ModelPlanner


def orb_step(minutes):
    return {"tool": "theta_orb", "arguments": {"range_minutes": minutes, "fee_bps": 5}}


class ThetaSampleAcceptanceTests(TestCase):
    def test_real_session_replay_and_followup(self):
        sample = getenv("FFA_THETA_ACCEPTANCE_CSV")
        if not sample:
            self.skipTest("Set FFA_THETA_ACCEPTANCE_CSV to the vendor STOCK/ohlc.csv.")

        contexts = []
        proposals = iter([
            [orb_step(15)],
            [orb_step(30), {"tool": "expiration_payoff", "arguments": {
                "legs": [["put", 1, "100", "2"]], "multiplier": 100,
                "fee_per_contract": "0.65", "illustrative": True,
            }}],
        ])

        class Provider(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                contexts.append(json.loads(payload["messages"][1]["content"]))
                content = json.dumps({"steps": next(proposals)})
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

        with TemporaryDirectory() as directory, serving(
            ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        ) as provider:
            db = Path(directory) / "runs.sqlite"
            planner = ModelPlanner(provider + "/v1/chat/completions", "fixture-model", None)
            with serving(Workstation(0, db, Path(sample), planner)) as origin:
                def submit(prompt, parent_id=None):
                    request = Request(origin + "/runs", json.dumps({
                        "prompt": prompt, "parent_id": parent_id,
                    }).encode(), {"Origin": origin, "Content-Type": "application/json"})
                    with urlopen(request, timeout=3) as response:
                        self.assertEqual(response.status, 201)
                        return json.load(response)

                initial = submit("Replay a 15-minute opening range at 5 bps per side.")
                followup = submit("Use 30 minutes and also chart an illustrative long put.", initial["id"])
                self.assertEqual(contexts[1]["prior_run"]["plan"], initial["plan"])
                for run, minutes in ((initial, 15), (followup, 30)):
                    evidence = run["result"]["steps"][0]["result"]
                    self.assertEqual(evidence["coverage"], {
                        "date": "2025-08-19", "timezone": "America/New_York", "regular_minutes": 390,
                    })
                    self.assertEqual(len(evidence["chart"]), 390)
                    self.assertEqual(evidence["chart"][0], ["2025-08-19T09:30:00-04:00", 642.99])
                    self.assertEqual(evidence["chart"][-1], ["2025-08-19T15:59:00-04:00", 639.77])
                    replay = evidence["evidence"]
                    self.assertEqual(replay["range_minutes"], minutes)
                    self.assertEqual(replay["fee_bps_per_side"], 5)
                    trade, = replay["trades"]
                    self.assertEqual((trade["entry_at"], trade["entry_price"]), ("2025-08-19T14:04:00+00:00", 643.57))
                    self.assertEqual((trade["exit_at"], trade["exit_price"]), ("2025-08-19T19:59:00+00:00", 639.39))
                    self.assertAlmostEqual(trade["pnl"], -74.880284, places=5)
                payoff = followup["result"]["steps"][1]["result"]
                self.assertEqual(payoff["evidence"]["minimum_pnl"], "-200.65")

            with serving(Workstation(0, db, None, None)) as reopened:
                for run in (initial, followup):
                    with urlopen(reopened + "/runs/" + run["id"], timeout=3) as response:
                        self.assertEqual(json.load(response), run)
