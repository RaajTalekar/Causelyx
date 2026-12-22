"""Benchmark runner.

Two experiments, both reproducible from the command line and the dashboard:

1. **End-to-end repair** - run the full pipeline on every case (x repeats) and
   record repair success, tokens, seconds and whether the faulty function was
   in the shortlist / selected by the re-ranker.
2. **Localization ablation** (no model needed) - compare the three retrieval
   variants: keyword only (Phase-I v1), + call-aware expansion (v2) and
   + failing-test evidence (final). Deterministic, so it can be re-run instantly.
"""
from __future__ import annotations

import csv
import json
import os
import statistics
import threading
import time
from dataclasses import replace
from typing import Callable, Dict, List, Optional

from causelyx.config import Config
from causelyx.localize.retriever import StaticAnalysisRetriever
from causelyx.pipeline import Pipeline, sandbox_copy
from causelyx.verify import VerificationModule

from .dataset import Case, load_cases

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(HERE, "results")

ABLATION_MODES = [
    ("v1", "Keyword only (Phase-I v1)", dict(use_callee_expansion=False, use_test_signal=False)),
    ("v2", "+ call-aware expansion (v2)", dict(use_callee_expansion=True, use_test_signal=False)),
    ("v3", "+ failing-test evidence (final)", dict(use_callee_expansion=True, use_test_signal=True)),
]


# --------------------------------------------------------------------------- #
# experiment 1 - end to end
# --------------------------------------------------------------------------- #
def run_case(case: Case, cfg: Config, repeat: int = 1, cancel: Optional[threading.Event] = None) -> Dict:
    cfg = case.config_for(cfg)
    work, cleanup = sandbox_copy(case.repo)
    first_pick: Dict = {}

    def watch(ev: Dict) -> None:
        if ev["type"] == "selected" and not first_pick:
            first_pick.update(ev["unit"])

    try:
        rep = Pipeline(cfg, on_event=watch, cancel=cancel).run(work, case.bug_report)
    finally:
        cleanup()
    short_hit = any(case.is_fault(u["file"], u["name"]) for u in rep.shortlist)
    rank = next((i + 1 for i, u in enumerate(rep.shortlist) if case.is_fault(u["file"], u["name"])), None)
    sel_hit = bool(first_pick) and case.is_fault(first_pick["file"], first_pick["name"])
    final = rep.selected or {}
    patched_ok = rep.status == "verified" and bool(final) and case.is_fault(final.get("file", ""), final.get("name", ""))
    return {
        "case": case.id, "title": case.title, "category": case.category,
        "difficulty": case.difficulty, "repeat": repeat, "status": rep.status,
        "fixed": rep.status == "verified", "attempts": len(rep.attempts),
        "shortlist_hit": short_hit, "fault_rank": rank, "shortlist_size": len(rep.shortlist),
        "selected_hit": sel_hit,
        "patched": f"{final.get('file', '')}::{final.get('qualname', '')}" if rep.status == "verified" else "",
        "fix_at_fault": patched_ok,
        "selected": f"{first_pick.get('file', '')}::{first_pick.get('qualname', '')}" if first_pick else "",
        "units_total": rep.units_total, "tokens_in": rep.tokens_in, "tokens_out": rep.tokens_out,
        "tokens": rep.tokens_total, "seconds": round(rep.total_seconds, 2),
        "message": rep.message,
        # Keep enough run-level detail to diagnose rejected repairs and reproduce
        # why verification accepted or rolled back each generated patch.
        "baseline_failed_tests": rep.baseline.failed_tests if rep.baseline else [],
        "attempt_log": [attempt.to_dict() for attempt in rep.attempts],
        "root_cause_category": rep.root_cause.category if rep.root_cause else "",
    }


def summarise(results: List[Dict]) -> Dict:
    n = len(results)
    if not n:
        return {}
    fixed = [r for r in results if r["fixed"]]
    secs = [r["seconds"] for r in results]

    def rate(sel):
        rows = [r for r in results if sel(r)]
        return round(100.0 * sum(1 for r in rows if r["fixed"]) / len(rows), 1) if rows else None

    cats = sorted({r["category"] for r in results})
    diffs = [d for d in ("easy", "medium", "hard") if any(r["difficulty"] == d for r in results)]
    return {
        "runs": n, "fixed": len(fixed), "repair_rate": round(100.0 * len(fixed) / n, 1),
        "correct_fix_rate": round(100.0 * sum(1 for r in results if r.get("fix_at_fault")) / n, 1),
        "plausible_only": sum(1 for r in results if r["fixed"] and not r.get("fix_at_fault")),
        "localization_recall": round(100.0 * sum(r["shortlist_hit"] for r in results) / n, 1),
        "selection_accuracy": round(100.0 * sum(r["selected_hit"] for r in results) / n, 1),
        "avg_attempts": round(statistics.mean(r["attempts"] for r in results), 2),
        "avg_tokens": round(statistics.mean(r["tokens"] for r in results), 1),
        "avg_seconds": round(statistics.mean(secs), 2),
        "median_seconds": round(statistics.median(secs), 2),
        "tokens_per_fix": round(sum(r["tokens"] for r in results) / len(fixed), 1) if fixed else None,
        "seconds_per_fix": round(sum(secs) / len(fixed), 2) if fixed else None,
        "by_category": {c: rate(lambda r, c=c: r["category"] == c) for c in cats},
        "by_difficulty": {d: rate(lambda r, d=d: r["difficulty"] == d) for d in diffs},
    }


def run_benchmark(cases: List[Case], cfg: Config, repeats: int = 1,
                  on_progress: Optional[Callable[[Dict], None]] = None,
                  cancel: Optional[threading.Event] = None) -> Dict:
    results: List[Dict] = []
    total = len(cases) * repeats
    done = 0
    started = time.time()
    for rep in range(1, repeats + 1):
        for case in cases:
            if cancel is not None and cancel.is_set():
                break
            if on_progress:
                on_progress({"type": "case_start", "case": case.id, "repeat": rep, "done": done, "total": total})
            res = run_case(case, cfg, rep, cancel)
            results.append(res)
            done += 1
            if on_progress:
                on_progress({"type": "case_done", "result": res, "done": done, "total": total,
                             "summary": summarise(results)})
    out = {
        "meta": {"backend": cfg.backend, "model": cfg.model, "repeats": repeats,
                 "cases": len(cases), "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                 "seconds": round(time.time() - started, 1), "config": cfg.to_dict()},
        "results": results, "summary": summarise(results),
    }
    return out


# --------------------------------------------------------------------------- #
# experiment 2 - localization ablation (deterministic, no model)
# --------------------------------------------------------------------------- #
def localization_ablation(cases: List[Case], cfg: Optional[Config] = None) -> Dict:
    cfg = cfg or Config(backend="baseline")
    rows: List[Dict] = []
    for case in cases:
        work, cleanup = sandbox_copy(case.repo)
        try:
            base = VerificationModule(work, case.config_for(cfg)).run()
            row = {"case": case.id, "category": case.category, "difficulty": case.difficulty, "modes": {}}
            for key, _label, flags in ABLATION_MODES:
                c = replace(cfg, **flags)
                loc = StaticAnalysisRetriever(c).localize(work, case.bug_report, base)
                hit = next((i + 1 for i, u in enumerate(loc.shortlist) if case.is_fault(u.file, u.name)), None)
                chars = sum(len(u.source) for u in loc.shortlist)
                row["modes"][key] = {"rank": hit, "size": len(loc.shortlist),
                                     "context_pct": round(100.0 * chars / max(loc.repo_tokens_est * 4, 1), 1),
                                     "fallback": loc.fallback}
            rows.append(row)
        finally:
            cleanup()
    summary = {}
    n = len(rows)
    for key, label, _ in ABLATION_MODES:
        ranks = [r["modes"][key]["rank"] for r in rows]
        summary[key] = {
            "label": label,
            "recall": round(100.0 * sum(1 for x in ranks if x) / n, 1) if n else 0,
            "top1": round(100.0 * sum(1 for x in ranks if x == 1) / n, 1) if n else 0,
            "top3": round(100.0 * sum(1 for x in ranks if x and x <= 3) / n, 1) if n else 0,
            "avg_size": round(statistics.mean(r["modes"][key]["size"] for r in rows), 1) if n else 0,
            "mrr": round(statistics.mean((1.0 / x if x else 0.0) for x in ranks), 3) if n else 0,
        }
    return {"rows": rows, "summary": summary, "cases": n}


# --------------------------------------------------------------------------- #
# persistence + CLI
# --------------------------------------------------------------------------- #
def save_result(data: Dict, path: str = "") -> str:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    if not path:
        tag = f"{data['meta']['backend']}-{time.strftime('%Y%m%d-%H%M%S')}"
        path = os.path.join(RESULTS_DIR, tag + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    csv_path = os.path.splitext(path)[0] + ".csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["case", "repeat", "solved", "attempts", "tokens", "seconds", "selected_hit", "shortlist_hit", "correct", "patched"])
        for r in data["results"]:
            w.writerow([r["case"], r["repeat"], int(r["fixed"]), r["attempts"], r["tokens"],
                        r["seconds"], int(r["selected_hit"]), int(r["shortlist_hit"]),
                        int(bool(r.get("fix_at_fault"))), r.get("patched", "")])
    return path


def print_ablation(ab: Dict) -> None:
    print(f"\nLocalization ablation on {ab['cases']} cases (no model used)")
    print(f"{'variant':36} {'recall':>7} {'top-1':>7} {'top-3':>7} {'MRR':>6} {'avg list':>9}")
    for key, s in ab["summary"].items():
        print(f"{s['label']:36} {s['recall']:>6}% {s['top1']:>6}% {s['top3']:>6}% {s['mrr']:>6} {s['avg_size']:>9}")


PLACEHOLDER_REPORTS = {"temporary", "temp", "todo", "tbd", "test", "x", "bug"}


def placeholder_cases(cases) -> List[str]:
    """Cases whose bug report is a placeholder or too short to describe a symptom."""
    return [c.id for c in cases
            if c.bug_report.strip().lower() in PLACEHOLDER_REPORTS or len(c.bug_report.split()) < 5]


def run_cli(a) -> int:
    from causelyx.cli import _cfg
    cases = load_cases(a.cases, a.only)
    if not cases:
        print(f"No cases found in {a.cases}")
        return 2
    bad = placeholder_cases(cases)
    if bad:
        print("Refusing to run: these cases still have a placeholder bug report, so the result would be meaningless:")
        for cid in bad:
            print(f"  - {cid}   (re-import it with --report \"your own sentence\")")
        return 2
    cfg = _cfg(a)
    if a.localization_only:
        print_ablation(localization_ablation(cases, cfg))
        return 0
    ok, msg = __import__("causelyx.llm.factory", fromlist=["make_backend"]).make_backend(cfg).available()
    if not ok:
        print(msg)
        return 2

    def progress(ev: Dict) -> None:
        if ev["type"] == "case_done":
            r = ev["result"]
            mark = "SOLVED" if r["fixed"] else "failed"
            print(f"[{ev['done']:>3}/{ev['total']}] {r['case']:26} {mark:7} attempts={r['attempts']} "
                  f"tokens={r['tokens']:>5} {r['seconds']:>6.1f}s  loc={'hit' if r['shortlist_hit'] else 'MISS'}")

    data = run_benchmark(cases, cfg, a.repeats, progress)
    s = data["summary"]
    print(f"\nrepair rate {s['repair_rate']}%  ({s['fixed']}/{s['runs']})   "
          f"localization recall {s['localization_recall']}%   selection accuracy {s['selection_accuracy']}%")
    print(f"correct fix rate (patched the faulty function) {s['correct_fix_rate']}%   "
          f"plausible-only (tests pass, different function changed): {s['plausible_only']}")
    print(f"avg tokens {s['avg_tokens']}   avg time {s['avg_seconds']}s   tokens per verified fix {s['tokens_per_fix']}")
    data["ablation"] = localization_ablation(cases, cfg)
    print_ablation(data["ablation"])
    path = save_result(data, a.out)
    print(f"\nSaved {path}")
    return 0
