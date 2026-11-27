"""Verify event alignment through the model-composed workstation HTTP endpoint."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen

from test_workstation_model import serving
from workstation.__main__ import Workstation


class CryptoEventStudyTests(TestCase):
    def test_publication_alignment_baseline_and_missing_market_data(self):
        start = datetime(2025, 8, 1, tzinfo=timezone.utc)
        candles = [[int((start + timedelta(days=i)).timestamp()), 99 + i, 101 + i,
                    100 + i, 101 + i, 200] for i in range(6)]
        csv = ("available_at\n2025-08-01T21:00:00-04:00\n2025-08-02T18:00:00Z\n"
               "2025-08-05T00:00:00Z\n")
        planner = Mock(model="fixture-model")
        planner.propose.return_value = {"steps": [{"tool": "crypto_event_study", "arguments": {
            "symbol": "SOL-USD", "start": "2025-08-01", "end": "2025-08-07", "holding_days": 2,
            "events_csv": "events.csv", "event_source": "Illustrative publications",
        }}]}
        with TemporaryDirectory() as directory, serving(
            Workstation(0, Path(directory) / "runs.sqlite", None, planner)
        ) as origin:
            def run(rows, attachment=csv):
                request = Request(origin + "/runs", json.dumps({
                    "prompt": "Compare SOL returns after these publications against other dates.",
                    "attachments": {"events.csv": attachment},
                }).encode(), {"Origin": origin, "Content-Type": "application/json"})
                with patch("workstation.coinbase.urlopen",
                           return_value=BytesIO(json.dumps(rows).encode())) as fetch:
                    with urlopen(request, timeout=3) as response:
                        self.assertEqual(response.status, 201)
                        return json.load(response)["result"]["steps"][0], fetch

            step, fetch = run(candles)
            self.assertEqual(step["status"], "completed")
            self.assertIn("SOL-USD", fetch.call_args.args[0].full_url)
            result = step["result"]
            self.assertEqual(result["source"]["events"]["raw_sha256"], sha256(csv.encode()).hexdigest())
            evidence = result["evidence"]
            self.assertEqual(evidence["events"]["count"], 1)
            self.assertEqual(evidence["baseline"]["count"], 3)
            self.assertAlmostEqual(evidence["events"]["mean"], 104 / 102 - 1)
            self.assertAlmostEqual(evidence["baseline"]["mean"], sum(2 / p for p in (100, 101, 103)) / 3)
            self.assertEqual(evidence["unmeasured_publications"], 1)
            self.assertEqual([o["entry_date"] for o in evidence["observations"]],
                             ["2025-08-03", "2025-08-03", "2025-08-06"])
            self.assertIn("missing 1 UTC days", run(candles[1:])[0]["error"])
            invalid, fetch = run(candles, "available_at\n2025-08-02T00:00:00\n")
            self.assertIn("Invalid event availability", invalid["error"])
            fetch.assert_not_called()
