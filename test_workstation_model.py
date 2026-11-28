"""Exercise the workstation and its model transport with loopback HTTP only."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from workstation.__main__ import Workstation
from workstation.planner import MAX_STEPS, ModelPlanner, run_research, tools_for, validate_value
from workstation.plan_schema import plan_schema


@contextmanager
def serving(server):
    with server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


class ModelTransportTests(TestCase):
    def test_provider_response_produces_saved_evidence_that_survives_an_outage(self):
        received = []
        status = 200
        proposal = {"steps": [{"tool": "expiration_payoff", "arguments": {
            "legs": [{"right": "put", "quantity": 1, "strike": "100", "premium": "2"}], "multiplier": 100,
            "fee_per_contract": "0.65", "illustrative": True,
        }}]}

        class Provider(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append((self.path, self.headers.get("Authorization"),
                                 json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(status)
                self.end_headers()
                if status == 200:
                    self.wfile.write(json.dumps({"choices": [
                        {"message": {"content": json.dumps(proposal)}}
                    ], "model": "fixture-r2", "system_fingerprint": "fp_fixture",
                        "usage": {"prompt_tokens": 98, "completion_tokens": 24, "total_tokens": 122,
                                  "private": "fixture-key"}, "internal": "fixture-key"}).encode())

        with TemporaryDirectory() as directory, serving(
            ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        ) as provider_origin:
            planner = ModelPlanner(provider_origin + "/tenant-private/v1/chat/completions", "fixture-model",
                                   "fixture-key", "json_schema")
            with serving(Workstation(0, Path(directory) / "runs.sqlite", None, planner)) as origin:
                def submit(prompt, parent_id=None):
                    request = Request(origin + "/runs", json.dumps({
                        "prompt": prompt, "parent_id": parent_id,
                    }).encode(), {"Origin": origin, "Content-Type": "application/json"})
                    with urlopen(request, timeout=3) as response:
                        self.assertEqual(response.status, 201)
                        return json.load(response)

                run = submit("Show an illustrative long put payoff.")
                self.assertEqual(run["plan"]["model"], "fixture-model")
                self.assertEqual(run["result"]["steps"][0]["plan"]["legs"], [["put", 1, "100", "2"]])
                self.assertEqual(run["result"]["steps"][0]["result"]["evidence"]["minimum_pnl"], "-200.65")
                self.assertEqual(run["result"]["model_provenance"], {
                    "provider_host": "127.0.0.1", "requested_model": "fixture-model",
                    "reported_model": "fixture-r2", "system_fingerprint": "fp_fixture",
                    "response_format": "json_schema",
                    "usage": {"prompt_tokens": 98, "completion_tokens": 24, "total_tokens": 122}})
                for private in ("tenant-private", "fixture-key"):
                    self.assertNotIn(private, json.dumps(run))
                path, authorization, payload = received[0]
                self.assertEqual((path, authorization), ("/tenant-private/v1/chat/completions", "Bearer fixture-key"))
                self.assertEqual(payload["model"], "fixture-model")
                self.assertNotIn("fixture-key", json.dumps(payload))
                self.assertEqual(payload["response_format"]["type"], "json_schema")
                schema = payload["response_format"]["json_schema"]["schema"]
                self.assertIn("expiration_payoff", json.dumps(schema))
                self.assertNotIn("document_excerpt", json.dumps(schema))
                system, user = payload["messages"]
                self.assertIn("expiration_payoff", system["content"])
                self.assertNotIn(run["prompt"], system["content"])
                self.assertNotIn("tools", json.loads(user["content"]))
                for status, expected in ((401, "denied access"), (403, "denied access"),
                                         (400, "response format"), (422, "response format"),
                                         (429, "quota limit"), (503, "could not complete planning")):
                    with self.subTest(status=status), self.assertRaises(HTTPError) as failure:
                        submit("Try a lower strike.", run["id"])
                    with failure.exception as response:
                        self.assertEqual(response.code, 422)
                        self.assertIn(expected, json.load(response)["error"])
                context = json.loads(received[1][2]["messages"][1]["content"])
                self.assertEqual(context["prior_run"]["plan"], run["plan"])
                self.assertNotIn("model_provenance", json.dumps(context))
                with urlopen(origin + "/runs/" + run["id"], timeout=3) as response:
                    self.assertEqual(json.load(response), run)
                with urlopen(origin + "/runs", timeout=3) as response:
                    self.assertEqual(json.load(response), [run])

    def test_connector_modes_and_timeout(self):
        settings = {"FFA_PLANNER_MODEL": "local", "FFA_PLANNER_URL": "http://localhost:8090/v1/chat/completions"}
        with patch.dict(os.environ, settings, clear=True):
            default = ModelPlanner.from_environment()
            self.assertEqual((default.response_format, default.timeout_seconds), ("text", 20))
            for mode in ("json_object", "json_schema"):
                os.environ.update(FFA_PLANNER_RESPONSE_FORMAT=mode, FFA_PLANNER_TIMEOUT_SECONDS="120")
                planner = ModelPlanner.from_environment()
                self.assertEqual((planner.response_format, planner.timeout_seconds), (mode, 120))
            for value in ("0", "301", "1.5", ""):
                os.environ["FFA_PLANNER_TIMEOUT_SECONDS"] = value
                with self.assertRaisesRegex(ValueError, "TIMEOUT_SECONDS"):
                    ModelPlanner.from_environment()
            os.environ["FFA_PLANNER_RESPONSE_FORMAT"] = "guess"
            with self.assertRaisesRegex(ValueError, "RESPONSE_FORMAT"):
                ModelPlanner.from_environment()

    def test_only_available_provider_metadata_is_retained(self):
        planner = ModelPlanner("https://models.example/private", "operator-alias", "fixture-key")
        receipt = planner.provenance({"model": "fixture-key", "system_fingerprint": "bad\nvalue",
                                     "usage": {"prompt_tokens": True, "completion_tokens": -1, "total_tokens": 0}})
        self.assertEqual(receipt, {"provider_host": "models.example", "requested_model": "operator-alias",
                                   "response_format": "text", "usage": {"total_tokens": 0}})
        self.assertNotIn("usage", planner.provenance({}))
        self.assertNotIn("usage", planner.provenance({"usage": "unknown"}))

    def test_text_and_object_modes_use_the_configured_wire_format_and_timeout(self):
        body = json.dumps({"choices": [{"message": {"content": '{"clarification":"Which symbol?"}'}}]}).encode()
        for mode in ("text", "json_object"):
            with self.subTest(mode=mode), patch("workstation.planner.build_opener") as opener:
                send = opener.return_value.open
                send.return_value = BytesIO(body)
                planner = ModelPlanner("http://localhost/v1/chat/completions", "local",
                                       response_format=mode, timeout_seconds=90)
                reply = planner.propose({"tools": {}, "prompt": "Study the price"})
                request, = send.call_args.args
                self.assertEqual(send.call_args.kwargs["timeout"], 90)
                payload = json.loads(request.data)
                if mode == "text":
                    self.assertNotIn("response_format", payload)
                else:
                    self.assertEqual(payload["response_format"], {"type": "json_object"})
                self.assertEqual(reply.proposal, {"clarification": "Which symbol?"})

    def test_repeated_named_leg_is_disclosed_before_calculation(self):
        planner = Mock(model="fixture")
        leg = {"right": "put", "quantity": 2, "strike": "97", "premium": "1.35"}
        args = {"legs": [leg, {**leg, "strike": "97.00"}], "multiplier": 100,
                "fee_per_contract": "0.60", "illustrative": False}
        planner.propose.return_value = {"steps": [{"tool": "expiration_payoff", "arguments": args},
            {"tool": "compare_values", "arguments": {"metric": "Price", "left_label": "A", "right_label": "B",
                                                     "left": 1, "right": 2}}]}
        _, result = run_research(planner, "Model the puts and compare the prices", None, None, {})
        self.assertEqual(result["status"], "partial")
        first, second = result["steps"]
        self.assertIn("repeated an option leg", first["error"])
        self.assertNotIn("result", first)
        self.assertEqual(second["result"]["evidence"]["change"], 1)
        args["legs"] = [["put", 1, "97", "1.35"], ["put", 1, "97", "1.35"]]
        _, legacy = run_research(planner, "Model the puts", None, None, {})
        self.assertEqual(legacy["status"], "completed")

    def test_schema_tracks_registered_tools_and_optional_fields(self):
        catalog = tools_for(Path("sample"), {"rules.md": "local content"})
        schema = plan_schema({name: tool.describe() for name, tool in catalog.items()}, MAX_STEPS)
        choices = schema["anyOf"][0]["properties"]["steps"]["items"]["anyOf"]
        arguments = {variant["properties"]["tool"]["const"]: variant["properties"]["arguments"]
                     for variant in choices}
        self.assertEqual(arguments.keys(), catalog.keys())
        for name, tool in catalog.items():
            self.assertEqual(set(arguments[name]["required"]), {key for key in tool.fields if not key.endswith("?")})
            self.assertEqual(arguments[name]["properties"].keys(), {key.rstrip("?") for key in tool.fields})
            self.assertFalse(arguments[name]["additionalProperties"])
        self.assertIn("last_line", arguments["document_excerpt"]["properties"])
        self.assertNotIn("last_line", arguments["document_excerpt"]["required"])
        with self.assertRaisesRegex(ValueError, "Payoff legs require"):
            validate_value([{"right": "put", "contracts": 1, "strike": "100", "premium": "2"}], "payoff_legs")
