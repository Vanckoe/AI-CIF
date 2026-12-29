"""Offline p-charts and Pareto tables. One independent process per CSV."""
import argparse
import csv
import sys
from collections import Counter, defaultdict
from math import sqrt

FIELDS = ["period", "id", "category", "minutes"]
UNRESOLVED = ("pending", "unknown", "conflict")


def read_events(file):
    rows = csv.DictReader(file, strict=True)
    if rows.fieldnames not in (FIELDS, FIELDS + ["status"]):
        raise ValueError("Expected period,id,category,minutes[,status]")
    seen = set()
    periods = defaultdict(Counter)
    defects, costs, missing = Counter(), Counter(), Counter()
    for row in rows:
        error = f"Invalid or duplicate row {rows.line_num}"
        if None in row or None in row.values():
            raise ValueError(error)
        period, uid, category, minutes = (row[k].strip() for k in FIELDS)
        status = row.get("status", "verified").strip()
        if not period or not uid or uid in seen:
            raise ValueError(error)
        seen.add(uid)
        counts = periods[period]
        if status in UNRESOLVED:
            if category or minutes:
                raise ValueError(error)
            counts[status] += 1
            continue
        if status != "verified" or not category:
            raise ValueError(error)
        counts["total"] += 1
        if category == "ok":
            if not minutes.isdecimal() or int(minutes) != 0:
                raise ValueError(error)
            continue
        counts["bad"] += 1
        defects[category] += 1
        if minutes == "":
            missing[category] += 1
        elif minutes.isdecimal():
            costs[category] += int(minutes)
        else:
            raise ValueError(error)
    if not seen:
        raise ValueError("No observations")
    return periods, defects, costs, missing


def chart(periods, baseline, issue, denominator):
    times = sorted(periods)
    p = None
    if baseline:
        base = [periods[t] for t in times[:baseline]]
        if any(not r[denominator] for r in base):
            print("Incomplete baseline: limits unavailable")
        else:
            p = sum(r[issue] for r in base) / sum(r[denominator] for r in base)
            print("Frozen baseline:", f"{p:.2%}")
            if p in (0, 1):
                print("Degenerate baseline: limits unavailable")
                p = None
    print("period | defects/total | rate | LCL UCL | flag")
    for i, t in enumerate(times):
        a, b = periods[t][issue], periods[t][denominator]
        if not b:
            print(t, "n/a: no verified observations")
            continue
        line = f"{t} {a}/{b} {a/b:.2%}"
        if p is not None:
            if min(p*b, (1-p)*b) + 1e-12 < 5:
                line += " sparse: no limits"
            else:
                d = 3*sqrt(p*(1-p)/b)
                lo, hi = max(0, p-d), min(1, p+d)
                line += f" {lo:.2%} {hi:.2%}"
                if i < baseline:
                    line += " base"
                if a/b < lo-1e-12 or a/b > hi+1e-12:
                    line += " SIGNAL"
        print(line)


def pareto(title, counts):
    print(title, "| count | share | cumulative")
    total, acc = sum(counts.values()), 0
    for category, count in counts.most_common():
        acc += count
        print(category, count, f"{count/total:.1%}" if total else "n/a",
              f"{acc/total:.1%}" if total else "n/a")


def report(file, baseline=0):
    periods, defects, costs, missing = read_events(file)
    if baseline and not 2 <= baseline < len(periods):
        raise ValueError("Need at least 2 baseline periods and 1 subsequent period")
    total = Counter()
    for values in periods.values():
        values["unresolved"] = sum(values[k] for k in UNRESOLVED)
        values["seen"] = values["total"] + values["unresolved"]
        total.update(values)
    if total["unresolved"]:
        print("Coverage: verified", total["total"], "/", total["seen"],
              *(f"{k}={total[k]}" for k in UNRESOLVED))
        print("Unresolved / observed. Do not extrapolate verified outcomes.")
        chart(periods, baseline, "unresolved", "seen")
    if not total["total"]:
        print("No verified observations: defect rate and Pareto unavailable")
        return
    print("Defective / total:", total["bad"], "/", total["total"])
    chart(periods, baseline, "bad", "total")
    pareto("Tasks", defects)
    if missing:
        print("Rework minutes unavailable: incomplete, missing", sum(missing.values()),
              "of", total["bad"], "defects. No cost ranking.")
        for category, count in missing.most_common():
            print("Missing minutes:", category, count)
    else:
        pareto("Rework minutes", costs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="+")
    parser.add_argument("--baseline", type=int, default=0)
    args = parser.parse_args()
    failed = False
    for name in args.csv:
        if len(args.csv) > 1:
            print("===", name, "===")
        try:
            with open(name, encoding="utf-8-sig", newline="") as f:
                report(f, args.baseline)
        except (OSError, ValueError, csv.Error) as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
