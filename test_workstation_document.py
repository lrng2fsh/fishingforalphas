"""Verify cited attachment ingestion at the normal research HTTP entry point."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
from urllib.request import Request, urlopen

from test_workstation_model import serving
from workstation.__main__ import Workstation


class DocumentTests(TestCase):
    def test_saved_excerpt_preserves_lines_and_keeps_attachment_out_of_planner_context(self):
        contents = "# Rules\r\n\r\nEnter after the close.\r\n<script>example</script>\r\n"
        planner = Mock(model="fixture")
        arguments = {"filename": "rules.md", "first_line": 2}
        planner.propose.return_value = {
            "steps": [{"tool": "document_excerpt", "arguments": arguments}],
        }
        with TemporaryDirectory() as directory, serving(
            Workstation(0, Path(directory) / "runs.sqlite", None, planner)
        ) as origin:
            def submit():
                request = Request(origin + "/runs", json.dumps({
                    "prompt": "Show the cited rules.", "attachments": {"rules.md": contents},
                }).encode(), {"Origin": origin, "Content-Type": "application/json"})
                with urlopen(request, timeout=3) as response:
                    self.assertEqual(response.status, 201)
                    return json.load(response)

            run = submit()
            context = planner.propose.call_args.args[0]
            self.assertEqual(context["attachments"], ["rules.md"])
            self.assertNotIn("Enter after the close.", json.dumps(context))
            step = run["result"]["steps"][0]
            self.assertEqual(step["plan"]["last_line"], 4)
            self.assertEqual(step["result"]["evidence"], {
                "line_count": 4, "text_sha256": sha256(contents.encode()).hexdigest(),
                "excerpt": [{"line": 2, "text": ""}, {"line": 3, "text": "Enter after the close."},
                            {"line": 4, "text": "<script>example</script>"}],
            })
            with urlopen(origin + "/runs/" + run["id"], timeout=3) as response:
                self.assertEqual(json.load(response), run)
            arguments["last_line"] = 5
            failed = submit()["result"]["steps"][0]
            self.assertEqual(failed["status"], "failed")
            self.assertIn("within the document's 4 lines", failed["error"])
