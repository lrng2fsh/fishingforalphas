"""Selection-aware follow-ups and immutable input comparisons over the local API."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from test_workstation_model import serving
from workstation.__main__ import Workstation
from workstation.followups import compare_steps


class SelectedStepTests(TestCase):
    def setUp(self):
        self.planner = Mock(model="fixture")
        directory = self.enterContext(TemporaryDirectory())
        self.server = Workstation(0, Path(directory) / "runs.sqlite", None, self.planner)
        self.origin = self.enterContext(serving(self.server))

    def post(self, prompt, **fields):
        request = Request(self.origin + "/runs", json.dumps({"prompt": prompt, **fields}).encode(),
                          {"Content-Type": "application/json", "Origin": self.origin})
        with urlopen(request, timeout=3) as response:
            self.assertEqual(response.status, 201)
            return json.load(response)

    @staticmethod
    def document(first, last):
        return {"tool": "document_excerpt", "arguments": {"filename": "rules.md", "first_line": first,
                                                         "last_line": last}}

    def test_selected_document_reused_with_revised_bytes_and_same_filename(self):
        old = "private original line\nsecond\nthird"
        new = "private revised line\nsecond\nthird"
        self.planner.propose.return_value = {"steps": [self.document(1, 1), self.document(2, 3)]}
        parent = self.post("Compare the excerpts.", attachments={"rules.md": old})
        self.planner.propose.return_value = {"steps": [self.document(2, 2)]}
        child = self.post("Shorten this excerpt.", parent_id=parent["id"], parent_step=2, attachments={"rules.md": new})
        context = self.planner.propose.call_args.args[0]
        selected = context["prior_run"]["selected_step"]
        self.assertEqual(selected, {"number": 2, "tool": "document_excerpt", "status": "completed",
                                    "plan": parent["result"]["steps"][1]["plan"]})
        self.assertNotIn("private original", json.dumps(context))
        self.assertNotIn("private revised", json.dumps(context))
        self.assertEqual(child["parent_step"], 2)
        diff = child["result"]["steps"][0]["parent_comparison"]
        self.assertEqual(diff, {"status": "compared", "arguments": [{"field": "last_line", "before": 3, "after": 2}],
                                "source_hashes": [{"field": "evidence.text_sha256",
                                                   "before": sha256(old.encode()).hexdigest(),
                                                   "after": sha256(new.encode()).hexdigest()}]})
        self.assertEqual(self.server.runs.get(parent["id"]), parent)
        self.assertEqual(self.server.runs.get(child["id"]), child)
        repeat = self.post("Repeat it.", parent_id=child["id"], parent_step=1, attachments={"rules.md": new})
        self.assertEqual(repeat["result"]["steps"][0]["parent_comparison"],
                         {"status": "compared", "arguments": [], "source_hashes": []})

    def test_invalid_selection_rejected_before_planning_and_run_only_context_preserved(self):
        self.planner.propose.return_value = {"steps": [self.document(1, 1)]}
        parent = self.post("Read rules.", attachments={"rules.md": "One line"})
        for fields in ({"parent_step": 1}, *({"parent_step": n, "parent_id": parent["id"]}
                                             for n in (0, -1, 2, True, "1", 1.5))):
            with self.subTest(fields=fields), self.assertRaises(HTTPError) as failure:
                self.post("Use this.", **fields)
            with failure.exception as response:
                self.assertEqual(response.code, 422)
        self.assertEqual(self.planner.propose.call_count, 1)
        self.assertEqual(self.server.runs.list(), [parent])
        child = self.post("Read again.", parent_id=parent["id"], attachments={"rules.md": "One line"})
        self.assertNotIn("selected_step", self.planner.propose.call_args.args[0]["prior_run"])
        self.assertNotIn("parent_step", child)
        self.assertNotIn("parent_comparison", child["result"]["steps"][0])

    def test_legacy_single_result_and_incomparable_steps(self):
        original = {"id": "a" * 32, "prompt": "Read rule", "plan": {"kind": "document", "filename": "rules.md",
                    "first_line": 1, "last_line": 1}, "result": {"evidence": {}}}
        self.server.runs.save(original)
        self.planner.propose.return_value = {"steps": [self.document(1, 1), self.document(1, 2), {
            "tool": "expiration_payoff", "arguments": {"legs": [["put", 1, "97", "1.35"]], "multiplier": 100,
                                                      "fee_per_contract": "0.60", "illustrative": False}}]}
        run = self.post("Review it.", parent_id=original["id"], parent_step=1, attachments={"rules.md": "One line"})
        matched, failed, different = [s["parent_comparison"] for s in run["result"]["steps"]]
        self.assertEqual(matched["source_hashes"], [{"field": "evidence.text_sha256",
                                                   "after": sha256(b"One line").hexdigest()}])
        self.assertEqual(failed, {"status": "unavailable", "before": "completed", "after": "failed"})
        self.assertEqual(different, {"status": "different_tool", "before": "document", "after": "expiration_payoff"})

    def test_retry_of_selected_failed_step_exposes_its_proposal_without_fabricating_resolved_inputs(self):
        bad = self.document(3, 4)
        self.planner.propose.return_value = {"steps": [self.document(1, 1), bad]}
        parent = self.post("Read both ranges.", attachments={"rules.md": "One line"})
        self.planner.propose.return_value = {"steps": [self.document(1, 1)]}
        child = self.post("Use the first line for this one.", parent_id=parent["id"], parent_step=2,
                          attachments={"rules.md": "One line"})
        focus = self.planner.propose.call_args.args[0]["prior_run"]["selected_step"]
        self.assertEqual(focus["status"], "failed")
        self.assertEqual(focus["proposed_arguments"], bad["arguments"])
        self.assertIn("within the document", focus["error"])
        self.assertEqual(child["result"]["steps"][0]["parent_comparison"],
                         {"status": "unavailable", "before": "failed", "after": "completed"})

    def test_nested_source_hashes_and_optional_fields(self):
        a, b = "a" * 64, "b" * 64
        before = {"plan": {"kind": "earnings", "opt": None},
                  "result": {"evidence": {"inputs": {"events": a}}, "source": {"market": {"raw_sha256": a}}}}
        after = {"plan": {"kind": "earnings", "windows": [2, 5]},
                 "result": {"evidence": {"inputs": {"events": b}}, "source": {"market": {"raw_sha256": a}}}}
        self.assertEqual(compare_steps(before, after), {"status": "compared",
                         "arguments": [{"field": "opt", "before": None}, {"field": "windows", "after": [2, 5]}],
                         "source_hashes": [{"field": "evidence.inputs.events", "before": a, "after": b}]})
