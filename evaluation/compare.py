"""Compare two benchmark result files (CSV or JSON), like the Phase-I report.

    python -m evaluation.compare evaluation/results/a.csv evaluation/results/b.csv
    python -m evaluation.compare a.csv b.csv --strict     # count only fixes made in the faulty function
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from typing import Dict, Tuple


def load(path: str, strict: bool = False) -> Dict[str, Tuple[int, int]]:
    solved: Dict[str, list] = defaultdict(list)
    if path.endswith(".json"):
        with open(path, encoding="utf-8") as fh:
            for r in json.load(fh)["results"]:
                solved[r["case"]].append(1 if (r.get("fix_at_fault") if strict else r["fixed"]) else 0)
    else:
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                solved[r["case"]].append(int(r["correct"] if strict else r["solved"]))
    return {k: (sum(v), len(v)) for k, v in solved.items()}


def main(argv=None) -> int:
    argv = list(argv or sys.argv[1:])
    strict = "--strict" in argv
    argv = [a for a in argv if a != "--strict"]
    if len(argv) != 2:
        print(__doc__)
        return 2
    a, b = load(argv[0], strict), load(argv[1], strict)
    print(f"{'case':30} {'before':>8} {'after':>8}")
    ta = tb = na = nb = 0
    for case in sorted(set(a) | set(b)):
        sa, sb = a.get(case, (0, 0)), b.get(case, (0, 0))
        ta, na, tb, nb = ta + sa[0], na + sa[1], tb + sb[0], nb + sb[1]
        mark = ""
        if sb[0] * max(sa[1], 1) > sa[0] * max(sb[1], 1):
            mark = "<-- better"
        elif sb[0] * max(sa[1], 1) < sa[0] * max(sb[1], 1):
            mark = "<-- worse"
        print(f"{case:30} {sa[0]}/{sa[1]:<6} {sb[0]}/{sb[1]:<6} {mark}")
    print(f"before: {ta}/{na} solved ({100 * ta // max(na, 1)}%)")
    print(f"after:  {tb}/{nb} solved ({100 * tb // max(nb, 1)}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
