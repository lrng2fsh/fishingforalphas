"""Run the workstation on a loopback-only HTTP server."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from workstation import holdout_history
from workstation.planner import ModelPlanner, run_research
from workstation.workflows import analyze_chain, analyze_earnings, analyze_scenario

ASSETS = {"/": ("index.html", "text/html"), "/ui.css": ("ui.css", "text/css"),
          "/ui.js": ("ui.js", "text/javascript")}
MAX_REQUEST = 8192
MAX_CHAIN_REQUEST = 2 * 1024 * 1024


def encode(value):
    def decimal(obj):
        if isinstance(obj, Decimal):
            return str(obj)
        raise TypeError(f"Unsupported JSON value: {type(obj).__name__}")
    return json.dumps(value, default=decimal, allow_nan=False).encode()


class Runs:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, payload BLOB NOT NULL)")
            holdout_history.initialize(connection)

    def query(self, statement, parameters=()):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            return connection.execute(statement, parameters).fetchall()

    def list(self):
        return [json.loads(row[0]) for row in self.query(
            "SELECT payload FROM runs ORDER BY rowid DESC LIMIT 30")]

    def get(self, run_id):
        rows = self.query("SELECT payload FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise ValueError("The referenced run could not be found.")
        return json.loads(rows[0][0])

    def save(self, run):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            holdout_history.record(connection, run)
            payload = encode(run)
            connection.execute("INSERT INTO runs VALUES (?, ?)", (run["id"], payload))
        return payload


class Workstation(ThreadingHTTPServer):
    def __init__(self, port, db_path, sample_path, planner=None):
        self.runs = Runs(db_path)
        self.sample_path = sample_path
        self.planner = planner
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, payload, media_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", f"{media_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def error(self, status, message):
        self.reply(status, encode({"error": message}))

    def valid_host(self):
        return self.headers.get_all("Host") in ([f"127.0.0.1:{self.server.server_port}"],
                                                [f"localhost:{self.server.server_port}"])

    def do_GET(self):
        if not self.valid_host():
            self.error(403, "Use the loopback workstation address.")
        elif self.path in ASSETS:
            name, media_type = ASSETS[self.path]
            self.reply(200, Path(__file__).with_name(name).read_bytes(), media_type)
        elif self.path == "/runs":
            self.reply(200, encode(self.server.runs.list()))
        elif re.fullmatch(r"/runs/[0-9a-f]{32}", self.path):
            try:
                run = self.server.runs.get(self.path.removeprefix("/runs/"))
            except ValueError as exc:
                self.error(404, str(exc))
            except sqlite3.Error:
                logging.exception("Workstation run lookup failed")
                self.error(500, "Saved run could not be loaded.")
            else:
                self.reply(200, encode(run))
        else:
            self.error(404, "Page not found.")

    def do_POST(self):
        if not self.valid_host() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
            self.error(403, "Run requests must come from the workstation origin.")
            return
        if self.path not in ("/runs", "/runs/exposure", "/runs/scenario", "/runs/earnings"):
            self.error(404, "Page not found.")
            return
        exposure = self.path == "/runs/exposure"
        limit = MAX_REQUEST if self.path == "/runs/scenario" else MAX_CHAIN_REQUEST
        lengths = self.headers.get_all("Content-Length", [])
        if (self.headers.get_content_type() != "application/json" or
                self.headers.get("Transfer-Encoding") is not None or len(lengths) != 1 or
                len(lengths[0]) > len(str(limit)) or not lengths[0].isascii() or not lengths[0].isdecimal() or
                not 0 < int(lengths[0]) <= limit):
            self.error(400, f"Expected a JSON request of at most {limit // 1024} KiB.")
            return
        self.connection.settimeout(10)
        try:
            body = json.loads(self.rfile.read(int(lengths[0])))
            parent_step = None
            if exposure:
                plan, result = analyze_chain(body)
                prompt = f"{plan['underlying']} chain exposure"
                parent_id, previous = None, {}
            elif self.path == "/runs/earnings":
                plan, result = analyze_earnings(body)
                prompt, parent_id, previous = "Pre-earnings IV study", None, {}
            elif self.path == "/runs/scenario":
                plan, result = analyze_scenario(body)
                prompt, parent_id, previous = "Multi-expiry options scenario", None, {}
            else:
                if not isinstance(body, dict) or body.keys() - {"prompt", "parent_id", "parent_step", "attachments"}:
                    raise ValueError("Expected a prompt and optional attachments, parent run ID and step.")
                prompt, parent_id = body.get("prompt"), body.get("parent_id")
                parent_step = body.get("parent_step")
                if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 4000:
                    raise ValueError("Enter a prompt of up to 4,000 characters.")
                if parent_id is not None and (not isinstance(parent_id, str) or len(parent_id) != 32):
                    raise ValueError("Invalid parent run ID.")
                parent = self.server.runs.get(parent_id) if parent_id else None
                previous = parent["plan"] if parent else {}
                attachments = body.get("attachments", {})
                if (not isinstance(attachments, dict) or len(attachments) > 6
                        or any(not 1 <= len(name) <= 200 or not isinstance(value, str)
                               or value.count("\n") > 12000 for name, value in attachments.items())):
                    raise ValueError("Attach up to six files with at most 12,000 lines each.")
                plan, result = run_research(self.server.planner, prompt.strip(), parent,
                                            self.server.sample_path, attachments, parent_step=parent_step)
            run = {"id": uuid4().hex, "created_at": datetime.now(timezone.utc).isoformat(),
                   "prompt": prompt.strip(), "parent_id": parent_id, "plan": plan,
                   "changes": {key: value for key, value in plan.items()
                               if previous.get(key) != value}, "result": result}
            if parent_step is not None:
                run["parent_step"] = parent_step
            payload = self.server.runs.save(run)
        except (ValueError, OverflowError) as exc:
            self.error(422, str(exc))
        except TimeoutError:
            self.error(408, "Request timed out.")
        except (OSError, sqlite3.Error):
            logging.exception("Workstation run failed")
            self.error(500, "Run could not be completed.")
        else:
            self.reply(201, payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--theta-sample", type=Path)
    args = parser.parse_args()
    with Workstation(args.port, args.db, args.theta_sample, ModelPlanner.from_environment()) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
