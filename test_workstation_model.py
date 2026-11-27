"""Exercise the workstation and its model transport with loopback HTTP only."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from workstation.__main__ import Workstation
from workstation.planner import ModelPlanner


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
            "legs": [["put", 1, "100", "2"]], "multiplier": 100,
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
                    ]}).encode())

        with TemporaryDirectory() as directory, serving(
            ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        ) as provider_origin:
            planner = ModelPlanner(provider_origin + "/v1/chat/completions", "fixture-model", "fixture-key")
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
                self.assertEqual(run["result"]["steps"][0]["result"]["evidence"]["minimum_pnl"], "-200.65")
                path, authorization, payload = received[0]
                self.assertEqual((path, authorization), ("/v1/chat/completions", "Bearer fixture-key"))
                self.assertEqual(payload["model"], "fixture-model")
                self.assertNotIn("fixture-key", json.dumps(payload))
                status = 503
                with self.assertRaises(HTTPError) as failure:
                    submit("Try a lower strike.", run["id"])
                with failure.exception as response:
                    self.assertEqual(response.code, 422)
                    self.assertIn("could not complete planning", json.load(response)["error"])
                context = json.loads(received[1][2]["messages"][1]["content"])
                self.assertEqual(context["prior_run"]["plan"], run["plan"])
                with urlopen(origin + "/runs/" + run["id"], timeout=3) as response:
                    self.assertEqual(json.load(response), run)
                with urlopen(origin + "/runs", timeout=3) as response:
                    self.assertEqual(json.load(response), [run])
