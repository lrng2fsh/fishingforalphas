"""Track the UTC dates covered by completed Coinbase daily research in this workstation."""
import json


MAX_REFERENCES = 6


def initialize(db):
    """Backfill the index once. The caller holds a write transaction."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='coinbase_daily_windows'").fetchone():
        return
    db.execute("""CREATE TABLE coinbase_daily_windows (
        run_id TEXT NOT NULL, step INTEGER NOT NULL, symbol TEXT NOT NULL, role TEXT NOT NULL,
        start TEXT NOT NULL, end_exclusive TEXT NOT NULL,
        PRIMARY KEY (run_id, step, role))""")
    db.execute("CREATE INDEX coinbase_daily_dates ON coinbase_daily_windows (symbol, end_exclusive, start)")
    for payload, in db.execute("SELECT payload FROM runs"):
        record(db, json.loads(payload), assess=False)


def record(db, run, *, assess=True):
    """Index every completed step before assessing holdouts shared within this plan."""
    steps = run.get("result", {}).get("steps", [run])
    holdouts = []
    for number, step in enumerate(steps, start=1):
        plan = step.get("plan", {})
        kind = plan.get("kind")
        if kind not in ("holdout", "crypto_event") or step.get("status", "completed") != "completed":
            continue
        result = step.get("result", {})
        source = result.get("source", {})
        if kind == "crypto_event":
            source = source.get("market", {})
        if source.get("provider") != "Coinbase Exchange":
            continue
        start, end = result["coverage"]["start"], result["coverage"]["end_exclusive"]
        symbol = plan["symbol"]
        if kind == "holdout":
            cutoff = plan["holdout_start"]
            windows = [("training", start, cutoff), ("holdout", cutoff, end)]
            holdouts.append((number, symbol, cutoff, end, result["evidence"]))
        else:
            windows = [("event_study", start, end)]
        db.executemany("INSERT INTO coinbase_daily_windows VALUES (?, ?, ?, ?, ?, ?)",
                       [(run["id"], number, symbol, role, first, last) for role, first, last in windows])
    if assess:
        for number, symbol, start, end, evidence in holdouts:
            evidence["evaluation_history"] = inspect_window(db, run["id"], number, symbol, start, end)


def inspect_window(db, run_id, step, symbol, start, end):
    rows = db.execute("""
        SELECT run_id, step, role, MAX(start, ?), MIN(end_exclusive, ?)
        FROM coinbase_daily_windows
        WHERE symbol = ? AND start < ? AND end_exclusive > ?
          AND NOT (run_id = ? AND step = ?)
        ORDER BY run_id = ?, start DESC, run_id, step, role
        LIMIT ?
    """, (start, end, symbol, end, start, run_id, step, run_id, MAX_REFERENCES + 1)).fetchall()
    status = "no_recorded_overlap"
    if rows:
        status = "shared_in_plan" if rows[0][0] == run_id else "previously_inspected"
    return {
        "scope": "Coinbase Exchange daily spot candles in this workstation",
        "symbol": symbol, "start": start, "end_exclusive": end, "status": status,
        "fresh_dates_required": bool(rows),
        "overlaps": [{"run_id": other_run, "step": other_step, "use": role,
                      "start": first, "end_exclusive": last}
                     for other_run, other_step, role, first, last in rows[:MAX_REFERENCES]],
        "more_overlaps": len(rows) > MAX_REFERENCES,
    }
