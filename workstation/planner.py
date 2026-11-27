"""Plan with an operator-configured model, execute with registered research tools."""
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
from hashlib import sha256
from math import isfinite
import os
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from workstation.event_study import crypto_event_study
from workstation.github_sources import NoRedirect, fetch_pinned_text
from workstation.workflows import (
    analyze_chain, analyze_earnings, analyze_orb_replay, analyze_scenario, crypto_holdout, expiration_payoff, theta_orb,
)

MAX_STEPS = 6
MAX_RESPONSE = 128 * 1024


@dataclass(frozen=True)
class Tool:
    kind: str
    description: str
    fields: dict
    run: object


def compare_values(args):
    difference = args["right"] - args["left"]
    if not isfinite(difference):
        raise ValueError("The comparison exceeds the supported numeric range.")
    return args, {"title": args["metric"], "evidence": {**args, "change": difference},
                  "notes": ["Change is right minus left, in the units returned by the source tools."]}


def document_excerpt(plan, document):
    if not plan["filename"].lower().endswith((".txt", ".md")):
        raise ValueError("Document excerpts support plain text and Markdown attachments.")
    if "\x00" in document or "\ufffd" in document:
        raise ValueError("Supply a UTF-8 text document.")
    lines = document.splitlines()
    first = plan["first_line"]
    last = plan.get("last_line", min(first + 39, len(lines)))
    if not 1 <= first <= last <= len(lines) or last - first >= 40:
        raise ValueError(f"Choose up to 40 lines within the document's {len(lines)} lines.")
    excerpt = [{"line": index, "text": lines[index - 1]} for index in range(first, last + 1)]
    if sum(len(row["text"]) for row in excerpt) > 12000:
        raise ValueError("The selected excerpt is too large. Select fewer lines.")
    return {**plan, "last_line": last}, {
        "title": plan["filename"] + " · source excerpt",
        "evidence": {"line_count": len(lines), "excerpt": excerpt,
                     "text_sha256": sha256(document.encode()).hexdigest()},
        "notes": ["Line numbers refer to the uploaded UTF-8 text. The saved run retains the selected text and a hash of the attachment."],
    }


def github_excerpt(plan, prompt):
    filename, text, revision = fetch_pinned_text(plan["url"], prompt)
    bounds = {key: value for key, value in plan.items() if key != "url"}
    resolved, result = document_excerpt({**bounds, "filename": filename}, text)
    result["source"] = {"url": plan["url"], "commit": revision}
    result["notes"] = ["Line numbers refer to the pinned GitHub file. The saved run retains the selected text and a hash of the full source."]
    return {**resolved, "url": plan["url"]}, result


def tools_for(sample_path, attachments, prompt=""):
    def attachment(filename):
        if filename not in attachments:
            raise ValueError(f"No attachment matches {filename!r}.")
        return attachments[filename]

    def with_files(function, args, names, *, retain_filenames=False):
        inputs = dict(args)
        for name in names:
            inputs[name] = attachment(inputs[name])
        plan, result = function(inputs)
        if retain_filenames:
            plan.update({name: args[name] for name in names})
        return plan, result

    catalog = {
        "document_excerpt": Tool("document", "Read cited lines from an attached UTF-8 .txt or .md document. Use one-based inclusive lines and at most 40 lines. For an overview start at line 1 and omit last_line.",
            {"filename": "string", "first_line": "integer", "last_line?": "integer"},
            lambda args: document_excerpt(args, attachment(args["filename"]))),
        "github_excerpt": Tool("document", "Read cited lines from a public GitHub .txt or .md blob URL supplied in this prompt and pinned to a full commit SHA. Use one-based inclusive lines and at most 40 lines.",
            {"url": "url", "first_line": "integer", "last_line?": "integer"},
            lambda args: github_excerpt(args, prompt)),
        "compare_values": Tool("comparison", "Compare two numeric values in the same units. Use result references for calculated values.",
            {"metric": "string", "left_label": "string", "right_label": "string",
             "left": "number", "right": "number"}, compare_values),
        "crypto_holdout": Tool("holdout", "Coinbase USD spot daily SMA holdout, end date exclusive.",
            {"symbol": "string", "start": "date", "end": "date", "holdout_start": "date",
             "windows": "integers", "fee_bps": "number"},
            lambda args: (args, crypto_holdout(args))),
        "crypto_event_study": Tool("crypto_event", "Measure Coinbase USD spot open-to-open returns after external event publications. Attach an events CSV with an offset-aware available_at column. End date is exclusive.",
            {"symbol": "string", "start": "date", "end": "date", "holding_days": "integer",
             "events_csv": "string", "event_source": "string"},
            lambda args: crypto_event_study(args, attachment(args["events_csv"]).encode())),
        "expiration_payoff": Tool("payoff", "Single expiration payoff. Each leg is [call or put, signed integer quantity, decimal strike string, decimal premium string].",
            {"legs": "rows", "multiplier": "integer", "fee_per_contract": "string", "illustrative": "boolean"},
            lambda args: (args, expiration_payoff(args))),
        "option_scenario": Tool("scenario", "European multi-expiry model. Legs are [right, signed quantity, strike string, premium string, expiration date, annual IV fraction]. Rate, dividend yield and IV shift are fractions.",
            {"legs": "rows", "valuation_date": "date", "spot": "number", "rate": "number",
             "dividend_yield": "number", "volatility_shift": "number"}, analyze_scenario),
        "chain_exposure": Tool("exposure", "Options chain exposure using an attached chain CSV filename. Use offset-aware timestamps. Positioning is calls-long-puts-short or calls-short-puts-long.",
            {"chain_csv": "string", "underlying": "string", "source": "string", "as_of": "string",
             "spot": "number", "positioning": "string", "expiry_limit?": "string",
             "convergence_threshold?": "number"},
            lambda args: with_files(analyze_chain, args, ("chain_csv",))),
        "orb_replay": Tool("orb_replay", "Replay a long-only equity ORB using attached point-in-time bars and session schedule CSVs. Fees are basis points per side.",
            {"bars_csv": "string", "sessions_csv": "string", "symbol": "string",
             "source": "string", "interval_minutes": "integer", "range_minutes": "integer",
             "fee_bps": "number"},
            lambda args: with_files(analyze_orb_replay, args, ("bars_csv", "sessions_csv"), retain_filenames=True)),
        "earnings_iv": Tool("earnings", "Point-in-time pre-earnings IV study using attached CSV filenames.",
            {"events_csv": "string", "iv_csv": "string", "sessions_csv": "string",
             "event_source": "string", "iv_source": "string", "iv_series": "string",
             "entry_sessions": "integer", "exit_sessions": "integer",
             "max_snapshot_age_minutes": "integer"},
            lambda args: with_files(analyze_earnings, args, ("events_csv", "iv_csv", "sessions_csv"))),
    }
    if sample_path is not None:
        catalog["theta_orb"] = Tool("orb", "Long-only ORB on the configured single-session ThetaData sample.",
            {"range_minutes": "integer", "fee_bps": "number"},
            lambda args: (args, theta_orb(args, sample_path)))
    return catalog


@dataclass(frozen=True)
class ModelPlanner:
    endpoint: str
    model: str
    api_key: str | None = None

    @classmethod
    def from_environment(cls):
        model = os.getenv("FFA_PLANNER_MODEL")
        if not model:
            return None
        endpoint = os.getenv("FFA_PLANNER_URL", "https://api.openai.com/v1/chat/completions")
        url = urlsplit(endpoint)
        if ((url.scheme != "https" and not (url.scheme == "http" and
              url.hostname in ("127.0.0.1", "localhost", "::1"))) or
                not url.hostname or url.username or url.password or url.query or url.fragment):
            raise ValueError("Planner requires an HTTPS or loopback HTTP Chat Completions URL.")
        return cls(endpoint, model, os.getenv("FFA_PLANNER_API_KEY"))

    def propose(self, context):
        instructions = (
            'Compose a read-only research plan from the supplied tools. Return only JSON, either '
            '{"steps":[{"tool":"tool_name","arguments":{"field":"value"}}]} '
            'or {"clarification":"specific missing information or capability"}. '
            'Use 1 to 6 ordered steps. A whole argument can reference an earlier result with '
            '{"step":0,"path":["evidence","field"]}; step numbers are zero-based. '
            'A ? suffix on a catalog field means optional; omit the suffix from argument names. '
            'File inputs are exact attachment filenames. Never invent real data, trades, '
            'provider coverage or user inputs. Label requested examples illustrative. '
            'Use explicit dates. For a follow-up, reuse the relevant prior arguments when appropriate.'
        )
        payload = {"model": self.model, "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": json.dumps(context, allow_nan=False)}],
            "max_completion_tokens": 2500}
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(self.endpoint, json.dumps(payload).encode(), headers)
        try:
            with build_opener(NoRedirect()).open(request, timeout=20) as response:
                raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ValueError("Planner response exceeded the size limit.")
            message = json.loads(raw)["choices"][0]["message"]["content"]
            return json.loads(message)
        except (URLError, TimeoutError) as exc:
            raise ValueError("The configured model endpoint could not complete planning.") from exc
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise ValueError("The model did not return a valid JSON research plan.") from exc


def reference(value, index):
    if (not isinstance(value, dict) or value.keys() != {"step", "path"}
            or type(value["step"]) is not int or not 0 <= value["step"] < index
            or not isinstance(value["path"], list) or not 1 <= len(value["path"]) <= 8
            or not all((isinstance(part, str) and len(part) <= 100)
                       or (type(part) is int and 0 <= part <= 12000) for part in value["path"])):
        raise ValueError("Invalid reference to an earlier research step.")


def validate_value(value, kind):
    if kind in ("string", "date"):
        valid = isinstance(value, str) and 1 <= len(value.strip()) <= 200
        if valid and kind == "date":
            valid = date.fromisoformat(value).isoformat() == value
    elif kind == "url":
        valid = isinstance(value, str) and 1 <= len(value) <= 1000
    elif kind == "number":
        valid = type(value) in (float, int) and isfinite(value)
    elif kind in ("integer", "boolean"):
        valid = type(value) is (int if kind == "integer" else bool)
    elif kind == "integers":
        valid = (isinstance(value, list) and 1 <= len(value) <= 20
                 and all(type(n) is int and 2 <= n <= 299 for n in value))
    else:
        valid = (isinstance(value, list) and 1 <= len(value) <= 12 and
                 all(isinstance(row, list) and len(row) in (4, 6) and
                     all(type(x) in (str, int, float) and
                         (len(x) <= 200 if isinstance(x, str) else isfinite(x)) for x in row)
                     for row in value))
    if not valid:
        raise ValueError(f"Invalid planner argument, expected {kind}.")


def resolve(value, results):
    target = results[value["step"]]["result"]
    try:
        for part in value["path"]:
            target = target[part]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("A planned input is missing from an earlier result.") from exc
    return target


def run_research(planner, prompt, parent, sample_path, attachments):
    if planner is None:
        raise ValueError("Configure FFA_PLANNER_MODEL and a Chat Completions endpoint to run research prompts.")
    catalog = tools_for(sample_path, attachments, prompt)
    previous = None if not parent else {"prompt": parent["prompt"], "plan": parent["plan"]}
    if previous and parent["plan"]["kind"] == "research":
        previous["resolved_steps"] = [
            {"plan": step["plan"], "status": step.get("status", "completed"),
             **({"error": step["error"]} if "error" in step else {})}
            for step in parent["result"]["steps"]
        ]
    proposal = planner.propose({
        "prompt": prompt, "prior_run": previous, "attachments": list(attachments),
        "today_utc": datetime.now(timezone.utc).date().isoformat(),
        "tools": {name: {"description": tool.description, "arguments": tool.fields}
                  for name, tool in catalog.items()},
    })
    if isinstance(proposal, dict) and proposal.keys() == {"clarification"}:
        message = proposal["clarification"]
        if isinstance(message, str) and 1 <= len(message.strip()) <= 500:
            raise ValueError(message)
    if (not isinstance(proposal, dict) or proposal.keys() != {"steps"}
            or not isinstance(proposal["steps"], list) or not 1 <= len(proposal["steps"]) <= MAX_STEPS):
        raise ValueError("The model must return a research plan with 1 to 6 steps.")
    for index, step in enumerate(proposal["steps"]):
        if (not isinstance(step, dict) or step.keys() != {"tool", "arguments"}
                or not isinstance(step["tool"], str) or step["tool"] not in catalog
                or not isinstance(step["arguments"], dict)):
            raise ValueError("The plan requested an unregistered or malformed research step.")
        fields = catalog[step["tool"]].fields
        required = {key for key in fields if not key.endswith("?")}
        args = step["arguments"]
        if not required <= args.keys() <= {key.rstrip("?") for key in fields}:
            raise ValueError(f"The plan supplied incorrect fields for {step['tool']}.")
        for key, value in args.items():
            if isinstance(value, dict):
                reference(value, index)
            else:
                validate_value(value, fields.get(key, fields.get(key + "?")))
    results = []
    for step in proposal["steps"]:
        tool = catalog[step["tool"]]
        entry = {"tool": step["tool"], "plan": {"kind": tool.kind}}
        dependencies = {value["step"] for value in step["arguments"].values()
                        if isinstance(value, dict)}
        blocked = sorted(index + 1 for index in dependencies if results[index]["status"] != "completed")
        if blocked:
            entry.update(status="blocked", error="Requires a completed result from step(s) " +
                         ", ".join(map(str, blocked)) + ".")
        else:
            try:
                args = {}
                for key, value in step["arguments"].items():
                    resolved = resolve(value, results) if isinstance(value, dict) else value
                    validate_value(resolved, tool.fields.get(key, tool.fields.get(key + "?")))
                    args[key] = resolved
                normalized, result = tool.run(args)
                entry.update(status="completed", plan={**normalized, "kind": tool.kind}, result=result)
            except ValueError as exc:
                entry.update(status="failed", error=str(exc)[:500])
            except (ArithmeticError, TypeError, KeyError):
                entry.update(status="failed", error=f"Invalid inputs for {step['tool']}.")
        results.append(entry)
    completed = sum(step["status"] == "completed" for step in results)
    status = "completed" if completed == len(results) else "partial" if completed else "failed"
    return ({"kind": "research", "model": planner.model, "steps": proposal["steps"]},
            {"title": "Research results", "steps": results, "status": status})
