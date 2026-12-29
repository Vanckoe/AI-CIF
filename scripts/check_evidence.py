"""Check a critical AICIF evidence packet offline. Never authorizes a release."""
import argparse
import json
import sys
from pathlib import Path

PLAN = {"revision", "author", "contract", "bounds", "actions", "properties", "mutants", "traces"}
COMMON = {"revision", "ref", "passed"}
LEVELS = {
    "requirements": {"contract", "positive", "negative"},
    "model": {"complete", "bounds", "skipped", "warnings", "actions", "properties", "witnessed"},
    "mutations": {"control", "killed", "survived"},
    "replay": {"actual"},
    "review": {"reviewer", "independent", "holdout", "agreements_checked", "critical"},
}


def text(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def names(items):
    return (isinstance(items, list) and bool(items) and all(map(text, items))
            and len(set(items)) == len(items))


def same(left, right):
    # JSON booleans and numbers must not compare equal.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False)


def valid_plan(plan, revision):
    if not (isinstance(plan, dict) and set(plan) == PLAN
            and text(revision) and plan.get("revision") == revision
            and all(text(plan.get(k)) for k in ("author", "bounds", "contract"))
            and all(names(plan.get(k)) for k in ("actions", "properties", "mutants"))):
        return False
    traces = plan.get("traces")
    return isinstance(traces, dict) and bool(traces) and all(
        text(key) and isinstance(t, dict) and set(t) == {"result", "effects"}
        and text(t["result"]) and isinstance(t["effects"], list)
        and all(map(text, t["effects"])) for key, t in traces.items())


def check(plan, packet, revision):
    """Return unresolved checks. References and declared roles need human review."""
    if not valid_plan(plan, revision):
        return ["plan"]
    if not isinstance(packet, dict) or set(packet) != set(LEVELS):
        return ["levels"]
    errors = []
    for level in LEVELS:
        data = packet[level]
        if not (isinstance(data, dict) and set(data) == (COMMON | LEVELS[level])
                and data.get("revision") == revision
                and text(data.get("ref")) and data.get("passed") is True):
            errors.append(level)
            continue
        if level == "requirements":
            ok = (data.get("contract") == plan["contract"]
                  and all(text(data.get(k)) for k in ("positive", "negative"))
                  and data["positive"] != data["negative"])
        elif level == "model":
            ok = (data.get("complete") is True and data.get("bounds") == plan["bounds"]
                  and data.get("skipped") == [] and data.get("warnings") == []
                  and all(names(data.get(k)) and set(data[k]) == set(plan[k])
                          for k in ("actions", "properties"))
                  and names(data.get("witnessed"))
                  and set(data["witnessed"]) == set(plan["properties"]))
        elif level == "mutations":
            ok = (data.get("control") is True and names(data.get("killed"))
                  and set(data["killed"]) == set(plan["mutants"])
                  and data.get("survived") == [])
        elif level == "replay":
            ok = same(data.get("actual"), plan["traces"])
        else:
            ok = (text(data.get("reviewer"))
                  and data["reviewer"].casefold() != plan["author"].casefold()
                  and data.get("independent") is True and data.get("holdout") is True
                  and data.get("agreements_checked") is True and data.get("critical") == [])
        if not ok:
            errors.append(level)
    return errors


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def invalid_number(_):
    raise ValueError("Non-finite number")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=invalid_number)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("packet", type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        issues = check(read(args.plan), read(args.packet), args.revision)
    except (OSError, ValueError, RecursionError) as exc:
        print("Invalid input:", exc, file=sys.stderr)
        return 2
    if issues:
        print("Unresolved:", ", ".join(issues))
        return 1
    print("Packet consistent. Verify sources, benefit and authorization separately.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
