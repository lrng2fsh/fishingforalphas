from importlib.metadata import PackageNotFoundError, version
import unittest

import test_earnings_research as earnings
import test_orb as orb
from test_research import fixture


def api_installed():
    try:
        return all(version(package) for package in ("fastapi", "httpx", "QuantLib"))
    except PackageNotFoundError:
        return False


@unittest.skipUnless(api_installed(), "API dependencies")
class ResearchApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from research_api import app

        self.client = TestClient(app, base_url="http://localhost")
        self.addCleanup(self.client.close)

    def test_holdout_uses_shared_reference_engine(self):
        bars = fixture([10, 11, 12, 13, 1], [10, 11, 12, 13, 20]).decode()
        response = self.client.post("/v1/research/holdout", json={
            "bars_csv": bars, "symbol": "FIXTURE", "asset": "equity",
            "holdout_start": "2025-01-05", "windows": [2],
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json()["holdout"]["trades"][0][2], 20)

    def test_orb_and_earnings_use_imported_data(self):
        rows, schedule = orb.session(orb.OrbTests.start, orb.OrbTests.prices)
        response = self.client.post("/v1/research/orb", json={
            "bars_csv": orb.HEADER + "".join(rows), "sessions_csv": earnings.SESSIONS + schedule,
            "symbol": "FIXTURE", "source": "synthetic fixture",
            "interval_minutes": 5, "range_minutes": 5,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["trades"][0]["entry_price"], 106)
        response = self.client.post("/v1/research/earnings-iv", json={
            "events_csv": earnings.EVENTS + earnings.EarningsStudyTests.event,
            "iv_csv": earnings.IV + earnings.EarningsStudyTests.iv,
            "sessions_csv": earnings.EarningsStudyTests.schedules.decode(),
            "event_source": "synthetic fixture", "iv_source": "synthetic fixture",
            "iv_series": "fixed fixture", "entry_sessions": 3,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["coverage"], {"measured": 1})

    def test_option_endpoints_preserve_exact_payoff_and_model_units(self):
        option = {"right": "call", "quantity": 1, "strike": "100", "premium": "3"}
        response = self.client.post("/v1/options/expiration-payoff", json={"legs": [option]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["maximum_pnl"])
        self.assertEqual(response.json()["minimum_pnl"], "-300")
        response = self.client.post("/v1/options/scenario", json={
            "legs": [{**option, "expiration": "2026-01-01", "volatility": 0.2}],
            "valuation_date": "2025-01-01", "spot": 100., "rate": 0.05, "multiplier": 1,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertAlmostEqual(response.json()["mark"], 10.4505835722)

    def test_validation_does_not_echo_invalid_csv_input(self):
        response = self.client.post("/v1/research/holdout", json={"bars_csv": {"private": "payload"}})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("payload", response.text)
        self.assertNotIn("input", response.json()["detail"][0])
        response = self.client.post("/v1/research/holdout", json={
            "bars_csv": "bad,csv", "symbol": "FIXTURE", "asset": "equity",
            "holdout_start": "2025-01-05", "windows": [2],
        })
        self.assertEqual(response.status_code, 422)
        self.assertIn("CSV requires", response.json()["detail"])

    def test_request_controls(self):
        from research_api import MAX_REQUEST_BYTES

        large = self.client.post("/v1/research/orb", content=b"a" * (MAX_REQUEST_BYTES + 1))
        self.assertEqual(large.status_code, 413)
        unframed = self.client.post("/v1/research/orb", content=iter([b"{}"]))
        self.assertEqual(unframed.status_code, 411)
        bad_host = self.client.get("/health", headers={"Host": "external.example"})
        self.assertEqual(bad_host.status_code, 400)
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_holdout_rejects_nonfinite_intermediate_values(self):
        bars = fixture([1e308, 1e308, 1, 1]).decode()
        response = self.client.post("/v1/research/holdout", json={
            "bars_csv": bars, "symbol": "FIXTURE", "asset": "equity",
            "holdout_start": "2025-01-04", "windows": [2],
        })
        self.assertEqual(response.status_code, 422)
        self.assertIn("numeric range", response.json()["detail"])

    def test_option_chain_exposure_reports_positioning_assumption(self):
        from test_exposure_research import CUTOFF, HEADER, chain_row

        response = self.client.post("/v1/options/exposure", json={
            "chain_csv": HEADER + chain_row("C1", "call", 100, 10),
            "underlying": "FIXTURE", "source": "synthetic fixture", "as_of": CUTOFF,
            "spot": 100, "positioning": "calls-long-puts-short",
        })
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["positioning"], "calls-long-puts-short")
        self.assertEqual(result["exposures"]["gamma_dollars_per_1pct_spot"], 2000)
