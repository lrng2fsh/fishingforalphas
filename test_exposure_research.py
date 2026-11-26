import unittest

from exposure_research import COLUMNS, run_exposure


HEADER = ",".join(COLUMNS) + "\n"
EARLY = "2026-01-16T14:00:00Z"
VISIBLE = "2026-01-16T16:00:00Z"
LATE = "2026-01-16T18:00:01Z"
CUTOFF = "2026-01-16T18:00:00Z"
EXPIRY = "2026-01-16T21:00:00Z"


def chain_row(contract, right, strike, oi, oi_at=EARLY, greeks_at=VISIBLE, expiry=EXPIRY):
    delta = ".5" if right == "call" else "-.5"
    return f"{contract},{right},{strike},{expiry},100,{oi},{oi_at},{greeks_at},{delta},.02,.1,-.01\n"


class ExposureTests(unittest.TestCase):
    def study(self, rows, positioning="calls-long-puts-short", **kwargs):
        return run_exposure((HEADER + "".join(rows)).encode(), underlying="FIXTURE",
                            source="synthetic chain", as_of=CUTOFF, spot=100,
                            positioning=positioning, **kwargs)

    def test_signed_exposure_units_and_centroids(self):
        rows = [chain_row("C1", "call", 100, 10), chain_row("P1", "put", 102, 5)]
        result = self.study(rows, convergence_threshold=3)
        self.assertEqual(result["oi_centroids"], {"call": 100., "put": 102.})
        self.assertEqual(result["centroid_gap"], 2)
        self.assertTrue(result["within_convergence_threshold"])
        self.assertEqual(result["exposures"], {
            "delta_dollars": 75000., "gamma_dollars_per_1pct_spot": 1000.,
            "vanna_delta_dollars_per_iv_point": 50.,
            "charm_delta_dollars_per_elapsed_day": -500.,
        })
        inverted = self.study(rows, positioning="calls-short-puts-long")
        self.assertEqual(inverted["exposures"], {key: -value for key, value in result["exposures"].items()})

    def test_hides_future_open_interest_and_greeks_independently(self):
        call = chain_row("C1", "call", 100, 10)
        rows = [chain_row("P1", "put", 100, 5, oi_at=LATE),
                chain_row("C1", "call", 100, 30, greeks_at=LATE), call]
        result = self.study(rows, convergence_threshold=3)
        self.assertEqual(result["contract_count"], 1)
        self.assertEqual(result["exposures"], self.study([call])["exposures"])
        self.assertIsNone(result["centroid_gap"])
        self.assertIsNone(result["within_convergence_threshold"])

    def test_filters_expiration_and_does_not_treat_zero_interest_as_a_centroid(self):
        rows = [chain_row("C1", "call", 100, 0),
                chain_row("P1", "put", 99, 50, expiry="2026-01-23T21:00:00Z"),
                chain_row("P2", "put", 99, 50, expiry=CUTOFF)]
        result = self.study(rows, expiry_limit=EXPIRY)
        self.assertEqual(result["contract_count"], 1)
        self.assertEqual(result["oi_centroids"], {"call": None, "put": None})

    def test_duplicate_or_identity_change_is_rejected(self):
        call = chain_row("C1", "call", 100, 10)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.study([call, call])
        with self.assertRaisesRegex(ValueError, "preserve"):
            self.study([call, chain_row("C1", "call", 105, 10, greeks_at=LATE)])
