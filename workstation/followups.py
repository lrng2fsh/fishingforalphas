"""Compare a new result with the saved step selected for a follow-up."""
import re


def selected_step(parent, number):
    if number is None:
        return None
    if not parent:
        raise ValueError("Choose a saved parent run before choosing a step.")
    steps = parent["result"]["steps"] if parent["plan"]["kind"] == "research" else [parent]
    if type(number) is not int or not 1 <= number <= len(steps):
        raise ValueError(f"Choose a parent step from 1 to {len(steps)}.")
    return steps[number - 1]


def changes(before, after):
    rows = []
    for key in sorted(before.keys() | after.keys()):
        if key in before and key in after and before[key] == after[key]:
            continue
        row = {"field": key}
        if key in before:
            row["before"] = before[key]
        if key in after:
            row["after"] = after[key]
        rows.append(row)
    return rows


def source_hashes(result):
    hashes = {}

    def collect(fields, prefix, *, nested=False, inputs=False):
        if not isinstance(fields, dict):
            return
        for key, value in fields.items():
            name = prefix + key
            if nested and isinstance(value, dict):
                collect(value, name + ".", nested=True)
            elif ((inputs or key.endswith("_sha256")) and isinstance(value, str)
                  and re.fullmatch("[0-9a-f]{64}", value)):
                hashes[name] = value

    evidence = result.get("evidence", {})
    collect(result, "")
    collect(evidence, "evidence.")
    collect(result.get("source", {}), "source.", nested=True)
    collect(evidence.get("inputs", {}), "evidence.inputs.", inputs=True)
    return hashes


def compare_steps(parent_step, child_step):
    before, after = parent_step["plan"], child_step["plan"]
    old_tool, new_tool = parent_step.get("tool"), child_step.get("tool")
    if before["kind"] != after["kind"] or (old_tool and new_tool and old_tool != new_tool):
        return {"status": "different_tool", "before": old_tool or before["kind"],
                "after": new_tool or after["kind"]}
    if "result" not in parent_step or "result" not in child_step:
        return {"status": "unavailable", "before": parent_step.get("status", "completed"),
                "after": child_step.get("status", "completed")}
    return {"status": "compared", "arguments": changes(before, after),
            "source_hashes": changes(source_hashes(parent_step["result"]), source_hashes(child_step["result"]))}
