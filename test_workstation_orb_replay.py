"""Exercise attached historical ORB data through the workstation research API."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import test_orb as fixture
from test_workstation_model import serving
from workstation.__main__ import Workstation


class OrbReplayTests(TestCase):
    def test_manual_replay_without_model_retains_evidence_and_rejects_invalid_inputs(self):
        rows, session = fixture.session(fixture.OrbTests.start, fixture.OrbTests.prices)
        body = {"bars_csv": fixture.HEADER + "".join(rows), "sessions_csv": "opens_at,closes_at\n" + session,
                "symbol": "FIXTURE", "source": "Illustrative session", "interval_minutes": 5,
                "range_minutes": 5, "fee_bps": 100}
        with TemporaryDirectory() as directory, serving(
            Workstation(0, Path(directory) / "runs.sqlite", None)
        ) as origin:
            def post(inputs):
                request = Request(origin + "/runs/orb", json.dumps(inputs).encode(),
                                  {"Origin": origin, "Content-Type": "application/json"})
                return urlopen(request, timeout=3)

            with post(body) as response:
                self.assertEqual(response.status, 201)
                run = json.load(response)
            self.assertEqual(run["plan"], {"kind": "orb_replay", **{
                key: value for key, value in body.items() if not key.endswith("_csv")}})
            evidence = run["result"]["evidence"]
            self.assertEqual(evidence["bars_sha256"], sha256(body["bars_csv"].encode()).hexdigest())
            trade, = evidence["trades"]
            self.assertEqual((trade["entry_price"], trade["exit_price"]), (106, 120))
            for invalid in ({"bars_csv": []}, {"range_minutes": 3}, {"fee_bps": True},
                            {"bars_csv": "a" * (1024 * 1024)}):
                with self.subTest(invalid_field=next(iter(invalid))), self.assertRaises(HTTPError) as failure:
                    post({**body, **invalid})
                with failure.exception as response:
                    self.assertEqual(response.code, 422)
            with urlopen(origin + "/runs", timeout=3) as response:
                self.assertEqual(json.load(response), [run])

    def test_multi_session_replay_keeps_resolved_input_provenance(self):
        first, morning = fixture.session("2025-10-31T09:30:00-04:00", fixture.OrbTests.prices)
        second, later = fixture.session(fixture.OrbTests.start, fixture.OrbTests.prices)
        bars = fixture.HEADER + "".join(first + second)
        schedule = "opens_at,closes_at\n" + morning + later
        args = {"bars_csv": "bars.csv", "sessions_csv": "sessions.csv", "symbol": "FIXTURE",
                "source": "Illustrative sessions", "interval_minutes": 5, "range_minutes": 5,
                "fee_bps": 100}
        planner = Mock(model="fixture")
        planner.propose.return_value = {"steps": [{"tool": "orb_replay", "arguments": args}]}
        with TemporaryDirectory() as directory, serving(
            Workstation(0, Path(directory) / "runs.sqlite", None, planner)
        ) as origin:
            def submit(payload):
                request = Request(origin + "/runs", json.dumps({
                    "prompt": "Replay the attached opening ranges.",
                    "attachments": {"bars.csv": payload, "sessions.csv": schedule},
                }).encode(), {"Origin": origin, "Content-Type": "application/json"})
                with urlopen(request, timeout=3) as response:
                    self.assertEqual(response.status, 201)
                    return json.load(response)

            run = submit(bars)
            step = run["result"]["steps"][0]
            self.assertEqual(step["status"], "completed")
            self.assertEqual(step["plan"], {**args, "kind": "orb_replay"})
            evidence = step["result"]["evidence"]
            self.assertEqual(evidence["bars_sha256"], sha256(bars.encode()).hexdigest())
            self.assertEqual(evidence["sessions_sha256"], sha256(schedule.encode()).hexdigest())
            self.assertEqual([row["entry_price"] for row in evidence["trades"]], [106, 106])
            self.assertEqual([row[0] for row in step["result"]["chart"]],
                             ["2025-10-31T13:55:00+00:00", "2025-11-28T14:55:00+00:00"])
            with urlopen(origin + "/runs/" + run["id"], timeout=3) as response:
                self.assertEqual(json.load(response), run)

            failed = submit(fixture.HEADER + "".join(first + second[1:]))["result"]["steps"][0]
            self.assertEqual(failed["status"], "failed")
            self.assertIn("Missing", failed["error"])
