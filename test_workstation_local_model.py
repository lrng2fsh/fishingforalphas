"""Opt-in qualification of a real Chat Completions model on loopback."""
from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from test_workstation_model import serving
from workstation.__main__ import Workstation
from workstation.planner import ModelPlanner

REPLAY = ("Compare 15-minute and 30-minute opening range breakouts on the configured "
          "ThetaData stock sample. Use 5 basis points of fees per side for both. Show both replays.")
FOLLOWUP = "Now rerun the same sample with a 20-minute opening range. Keep the fee the same."
FOCUSED_FOLLOWUP = "Rerun only this opening range at 12 basis points per side. Keep its original range and sample."
PAYOFF = ("Chart my expiration payoff for two long puts at the same $97 strike. I paid $1.35 "
          "per share for each put. Each contract covers 100 shares and the entry fee is $0.60 per contract.")


@skipUnless(os.getenv("FFA_VERIFY_LOCAL_MODEL") == "1", "Set FFA_VERIFY_LOCAL_MODEL=1 for local inference.")
class LocalModelTests(TestCase):
    def setUp(self):
        self.planner = ModelPlanner.from_environment()
        if self.planner is None or urlsplit(self.planner.endpoint).hostname not in ("localhost", "127.0.0.1", "::1"):
            self.fail("Set FFA_PLANNER_MODEL and a loopback FFA_PLANNER_URL for local model verification.")
        self.db = Path(self.enterContext(TemporaryDirectory())) / "runs.sqlite"

    def submit(self, origin, prompt, parent=None, parent_step=None):
        request = Request(origin + "/runs", json.dumps({"prompt": prompt, "parent_id": parent,
                          "parent_step": parent_step}).encode(),
                          {"Content-Type": "application/json", "Origin": origin})
        try:
            with urlopen(request, timeout=self.planner.timeout_seconds + 10) as response:
                self.assertEqual(response.status, 201)
                run = json.load(response)
        except HTTPError as error:
            with error:
                self.fail(f"Local model run returned HTTP {error.code}: {json.load(error)['error']}")
        self.assertEqual(run["result"]["status"], "completed", [s.get("error") for s in run["result"]["steps"]])
        receipt = run["result"]["model_provenance"]
        self.assertEqual(receipt["provider_host"], urlsplit(self.planner.endpoint).hostname)
        self.assertEqual(receipt["requested_model"], self.planner.model)
        self.assertEqual(receipt["response_format"], self.planner.response_format)
        with urlopen(origin + "/runs/" + run["id"], timeout=3) as response:
            self.assertEqual(json.load(response), run)
        return run

    def test_requested_replays_and_linked_followup(self):
        sample = os.getenv("FFA_THETA_ACCEPTANCE_CSV")
        if not sample:
            self.skipTest("Set FFA_THETA_ACCEPTANCE_CSV to the original STOCK/ohlc.csv.")
        with serving(Workstation(0, self.db, Path(sample), self.planner)) as origin:
            initial = self.submit(origin, REPLAY)
            followup = self.submit(origin, FOLLOWUP, initial["id"])
            for number, source in enumerate(initial["result"]["steps"], 1):
                if source["tool"] != "theta_orb":
                    continue
                with self.subTest(selected_range=source["plan"]["range_minutes"]):
                    focused = self.submit(origin, FOCUSED_FOLLOWUP, initial["id"], number)
                    self.assertEqual(focused["parent_step"], number)
                    changed, = focused["result"]["steps"]
                    self.assertEqual(changed["plan"], {**source["plan"], "fee_bps": 12})
                    self.assertEqual(changed["parent_comparison"], {"status": "compared",
                                     "arguments": [{"field": "fee_bps", "before": 5, "after": 12}],
                                     "source_hashes": []})
        self.assertEqual(followup["parent_id"], initial["id"])
        for run, ranges in ((initial, [15, 30]), (followup, [20])):
            steps = run["result"]["steps"]
            self.assertTrue(all(step["tool"] in ("theta_orb", "compare_values") for step in steps))
            replays = [step for step in steps if step["tool"] == "theta_orb"]
            self.assertEqual(sorted(step["plan"]["range_minutes"] for step in replays), ranges)
            for step in replays:
                evidence = step["result"]["evidence"]
                self.assertEqual(step["result"]["coverage"]["regular_minutes"], 390)
                self.assertEqual(evidence["fee_bps_per_side"], 5)
                trade, = evidence["trades"]
                self.assertEqual((trade["entry_price"], trade["exit_price"]), (643.57, 639.39))
                self.assertAlmostEqual(trade["pnl"], -74.880284, places=5)

    def test_user_supplied_position_quantity_and_payoff(self):
        with serving(Workstation(0, self.db, None, self.planner)) as origin:
            run = self.submit(origin, PAYOFF)
        step, = run["result"]["steps"]
        self.assertEqual(step["tool"], "expiration_payoff")
        plan = step["plan"]
        self.assertIs(plan["illustrative"], False)
        self.assertEqual((plan["multiplier"], Decimal(plan["fee_per_contract"])), (100, Decimal("0.60")))
        self.assertTrue(all(right == "put" and quantity > 0 and Decimal(strike) == 97
                            and Decimal(premium) == Decimal("1.35")
                            for right, quantity, strike, premium in plan["legs"]))
        self.assertEqual(sum(leg[1] for leg in plan["legs"]), 2, plan["legs"])
        evidence = step["result"]["evidence"]
        self.assertEqual(Decimal(evidence["minimum_pnl"]), Decimal("-271.20"))
        self.assertEqual(Decimal(evidence["maximum_pnl"]), Decimal("19128.80"))

    def test_unequal_long_and_short_contract_counts(self):
        prompt = ("Show the expiration P/L for my call position: long three 105-strike calls at $2.10 "
                  "and short one 112-strike call at $0.80. The premiums are per share, all options "
                  "expire together, the multiplier is 100 and entry commission is $0.45 per contract.")
        with serving(Workstation(0, self.db, None, self.planner)) as origin:
            run = self.submit(origin, prompt)
        step, = run["result"]["steps"]
        self.assertEqual(step["tool"], "expiration_payoff")
        legs = sorted((right, quantity, Decimal(strike), Decimal(premium))
                      for right, quantity, strike, premium in step["plan"]["legs"])
        self.assertEqual(legs, [("call", -1, 112, Decimal("0.80")), ("call", 3, 105, Decimal("2.10"))])
        evidence = step["result"]["evidence"]
        self.assertEqual(Decimal(evidence["minimum_pnl"]), Decimal("-551.80"))
        self.assertIsNone(evidence["maximum_pnl"])
        self.assertEqual(Decimal(evidence["upper_tail_slope"]), 200)
