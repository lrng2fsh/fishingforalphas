from datetime import date
from importlib.util import find_spec
from pathlib import Path
import unittest
from unittest.mock import patch


@unittest.skipUnless(find_spec("streamlit"), "browser prototype dependencies")
class OptionsViewTests(unittest.TestCase):
    def test_populated_payoff_renders_metrics_and_report_control(self):
        import pandas as pd
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        app.radio[0].set_value("Options lab").run()
        self.assertFalse(app.exception)
        self.assertTrue(app.info)
        app.text_input[0].set_value("FIXTURE")
        app.date_input[0].set_value(date(2026, 12, 18))
        rows = pd.DataFrame(
            [("call", 1, 95, 7), ("call", -2, 100, 4), ("call", 1, 105, 2)],
            columns=["right", "quantity", "strike", "premium"],
        )
        with patch("streamlit.data_editor", return_value=rows):
            app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual([metric.value for metric in app.metric],
                         ["-102.60", "397.40", "-102.60"])
        self.assertTrue(app.get("download_button"))

    @unittest.skipUnless(find_spec("QuantLib"), "QuantLib pricing dependency")
    def test_multi_expiry_scenario_renders_model_and_greeks(self):
        import pandas as pd
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        app.radio[0].set_value("Options lab").run()
        app.radio[1].set_value("Multi-expiry scenario").run()
        self.assertFalse(app.exception)
        rows = pd.DataFrame(
            [("put", -1, 105, 5, date(2026, 12, 18), 25),
             ("put", 1, 100, 7, date(2027, 1, 15), 25)],
            columns=["right", "quantity", "strike", "premium", "expiration", "iv_pct"],
        )
        app.text_input[0].set_value("FIXTURE")
        app.date_input[0].set_value(date(2026, 12, 17))
        app.number_input[0].set_value(100.)
        with patch("streamlit.data_editor", return_value=rows):
            app.run()
            app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual(len(app.metric), 7)
        self.assertTrue(app.get("download_button"))

    def test_chain_exposure_upload(self):
        from streamlit.testing.v1 import AppTest
        from test_exposure_research import CUTOFF, HEADER, chain_row

        app = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        app.radio[0].set_value("Options lab").run()
        app.radio[1].set_value("Chain exposure").run()
        payload = HEADER + chain_row("C1", "call", 100, 10) + chain_row("P1", "put", 102, 5)
        app.get("file_uploader")[0].upload("chain.csv", payload.encode(), "text/csv")
        for field, value in zip(app.text_input, ("FIXTURE", "synthetic fixture", CUTOFF, "")):
            field.set_value(value)
        app.number_input[0].set_value(100.)
        app.selectbox[0].set_value("calls-long-puts-short")
        app.run()
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual([metric.value for metric in app.metric], ["100.00", "102.00", "2.00"])
        self.assertTrue(app.get("download_button"))
