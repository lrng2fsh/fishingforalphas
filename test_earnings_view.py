from importlib.util import find_spec
from pathlib import Path
import unittest

import test_earnings_research as fixtures


@unittest.skipUnless(find_spec("streamlit"), "browser prototype dependencies")
class EarningsViewTests(unittest.TestCase):
    def test_uploads_render_study_summary(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        app.radio[0].set_value("Earnings research").run()
        inputs = ((fixtures.EVENTS + fixtures.EarningsStudyTests.event).encode(),
                  (fixtures.IV + fixtures.EarningsStudyTests.iv).encode(), fixtures.EarningsStudyTests.schedules)
        for upload, name, payload in zip(app.get("file_uploader"),
                                         ("events", "iv", "sessions"), inputs):
            upload.upload(f"{name}.csv", payload, "text/csv")
        for field in app.text_input:
            field.set_value("synthetic fixture")
        app.number_input[0].set_value(3)
        app.run()
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual([metric.value for metric in app.metric], ["1", "+10.00", "100.0%"])
        self.assertTrue(app.get("download_button"))
