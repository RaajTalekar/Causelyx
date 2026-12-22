"""Command-line interface.

    python -m causelyx fix <repo> --bug "..."          locate -> repair -> verify -> explain
    python -m causelyx localize <repo> --bug "..."     localization only (no model needed)
    python -m causelyx serve                            web dashboard
    python -m causelyx bench                            evaluation on the bug dataset
    python -m causelyx doctor                           check the environment

Exit codes: 0 verified fix - 1 no verified fix - 2 run could not be performed
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict

from . import __version__
from .config import DEFAULT_HOST, DEFAULT_MODEL, Config
from .llm.factory import make_backend
from .pipeline import Pipeline, sandbox_copy
from .report import to_markdown

USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


BLUE, VIOLET, AMBER, TEAL, GREEN, RED, DIM, BOLD = "34", "35", "33", "36", "32", "31", "2", "1"


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--backend", default="ollama", choices=["ollama", "openai", "baseline"],
                   help="ollama = local model (default); baseline = rule-based, no model")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--host", default=DEFAULT_HOST, help="model server address")
    p.add_argument("--api-key", default="", help="hosted backend only")
    p.add_argument("--attempts", type=int, default=3, help="maximum repair attempts")
    p.add_argument("--top-k", type=int, default=8, help="shortlist size K")
    p.add_argument("--no-callee", action="store_true", help="disable call-aware expansion")
    p.add_argument("--no-test-signal", action="store_true",
                   help="disable failing-test evidence (paper-exact Phase-I localization)")
    p.add_argument("--no-explain", action="store_true", help="skip root-cause analysis")
    p.add_argument("--evidence", action="store_true",
                   help="show failing-test output to the model on the first attempt")
    p.add_argument("--class-context", action="store_true",
                   help="for methods, also show the class code that defines the attributes they use")
    p.add_argument("--runner", default="auto", choices=["auto", "pytest", "builtin"])
    p.add_argument("--python", default="", help="interpreter used to run the target's tests")
    p.add_argument("--timeout", type=float, default=120.0, help="test run time limit (s)")


def _cfg(a) -> Config:
    return Config(backend=a.backend, model=a.model, host=a.host, api_key=a.api_key,
                  max_attempts=a.attempts, top_k=a.top_k,
                  use_callee_expansion=not a.no_callee, use_test_signal=not a.no_test_signal,
                  explain=not a.no_explain, evidence_first_attempt=a.evidence, class_context=a.class_context,
                  runner=a.runner, python=a.python, test_timeout=a.timeout)


def printer(ev: Dict) -> None:
    t = ev["type"]
    if t == "run_start":
        print(c("Causelyx", BOLD) + f"  backend={ev['label']}  local={ev['local']}")
        print(c("Bug: ", DIM) + ev["bug_report"].strip())
    elif t == "baseline":
        tr = ev["test_run"]
        print(c("\n[1] Baseline ", BLUE) + f"({ev['runner']}): {tr['failed'] + tr['errors']} failing, "
              f"{tr['passed']} passing" + ("" if tr["clean"] else c(f"  UNCLEAN: {tr['reason']}", RED)))
        for tid in tr["failed_tests"][:5]:
            print(c(f"      x {tid}", RED))
    elif t == "index":
        print(c("\n[2] Localization ", VIOLET) + f"{ev['units_total']} functions in {ev['files_total']} files; "
              f"keywords: {', '.join(ev['keywords'][:8])}")
    elif t == "shortlist":
        print(c("    shortlist" + (" (small-repo fallback)" if ev["fallback"] else ""), DIM))
        for u in ev["units"]:
            extra = f" +test {u['test_signal']:g}" if u["test_signal"] else ""
            print(f"      - {u['file']}::{u['qualname']}  score={u['score']:g}{extra}  [{u['origin']}]")
    elif t == "selected":
        u = ev["unit"]
        print(c(f"    -> selected {u['qualname']} ", BOLD) + c(f"({u['file']}:{u['start']}-{u['end']})", DIM))
        print(c(f"       {ev['reason']}", DIM))
    elif t == "attempt_start":
        print(c(f"\n[3] Repair attempt {ev['number']}/{ev['max']} ", AMBER) + f"on {ev['unit']['qualname']}")
    elif t == "patch":
        for line in ev["diff"].splitlines()[2:]:
            col = GREEN if line.startswith("+") else RED if line.startswith("-") else DIM
            print("      " + c(line, col))
    elif t == "verify_result":
        tr = ev["test_run"]
        tag = c("PASS", GREEN) if ev["accepted"] else c("FAIL", RED)
        print(c("[4] Verify ", TEAL) + f"{tag}  {tr['passed']} passed, {tr['failed'] + tr['errors']} failed"
              + (f"  ({tr['reason']})" if tr["reason"] else ""))
    elif t == "rollback":
        print(c("    rolled back - original file restored", DIM))
    elif t == "switch_unit":
        print(c(f"    switching to next candidate: {ev['to']['qualname']}", AMBER))
    elif t == "root_cause":
        rc = ev["root_cause"]
        print(c("\n[5] Root cause ", GREEN) + c(f"[{rc['category']}]", BOLD))
        print("    " + rc["summary"])
        print(c("    Why the test failed: ", DIM) + rc["why_tests_failed"])
        print(c("    Prevention: ", DIM) + rc["prevention"])


def cmd_fix(a) -> int:
    repo = os.path.abspath(a.repo)
    if a.bug_file:
        with open(a.bug_file, encoding="utf-8") as fh:
            bug = fh.read()
    else:
        bug = a.bug or ""
    cleanup = None
    work = repo
    if a.sandbox and os.path.isdir(repo):
        work, cleanup = sandbox_copy(repo)
        print(c(f"(sandbox copy: {work})", DIM))
    try:
        rep = Pipeline(_cfg(a), on_event=printer).run(work, bug)
    finally:
        if cleanup:
            cleanup()
    colour = {"verified": GREEN, "not_fixed": RED, "could_not_run": AMBER}[rep.status]
    print("\n" + c(f"== {rep.status.upper().replace('_', ' ')} ==", colour) + "  " + rep.message)
    if rep.status != "could_not_run":
        saved = f"  (est. {rep.tokens_in * 100 // max(rep.repo_tokens_est, 1)}% of repo shown to model)" \
            if rep.repo_tokens_est else ""
        print(c(f"tokens: {rep.tokens_total} (in {rep.tokens_in}/out {rep.tokens_out}){saved}   "
                f"time: {rep.total_seconds:.1f}s   repository: {rep.repo_state}", DIM))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(rep.to_dict(), fh, indent=2)
        print(f"JSON report written to {a.json}")
    if a.markdown:
        with open(a.markdown, "w", encoding="utf-8") as fh:
            fh.write(to_markdown(rep))
        print(f"Markdown report written to {a.markdown}")
    return {"verified": 0, "not_fixed": 1, "could_not_run": 2}[rep.status]


def cmd_localize(a) -> int:
    from .localize.retriever import StaticAnalysisRetriever
    from .verify import VerificationModule
    cfg = _cfg(a)
    repo = os.path.abspath(a.repo)
    base = None
    if cfg.use_test_signal:
        base = VerificationModule(repo, cfg).run()
    loc = StaticAnalysisRetriever(cfg).localize(repo, a.bug, base)
    print(f"{loc.units_total} functions / {loc.files_total} files; keywords: {', '.join(loc.keywords)}")
    if not loc.shortlist:
        print(loc.empty_reason)
        return 2
    for i, u in enumerate(loc.shortlist, 1):
        extra = f" +test {u.test_signal:g}" if u.test_signal else ""
        print(f"{i:>2}. {u.file}::{u.qualname} (lines {u.start}-{u.end}) score={u.score:g}{extra} [{u.origin}]")
    return 0


def cmd_serve(a) -> int:
    from .server.app import serve
    serve(a.host, a.port, open_browser=not a.no_browser)
    return 0


def cmd_bench(a) -> int:
    from evaluation.benchmark import run_cli
    return run_cli(a)


def cmd_doctor(a) -> int:
    import importlib.util
    import subprocess
    ok = True
    print(f"Causelyx {__version__}  -  Python {sys.version.split()[0]}")
    if sys.version_info < (3, 9):
        print(c("  x Python 3.9+ is required", RED)); ok = False
    else:
        print(c("  ok Python version", GREEN))
    has_pytest = importlib.util.find_spec("pytest") is not None
    print(c("  ok pytest installed", GREEN) if has_pytest else
          c("  ! pytest not installed - the built-in runner will be used (pip install pytest recommended)", AMBER))
    cfg = Config(backend="ollama", model=a.model, host=a.host)
    good, msg = make_backend(cfg).available()
    print(c(f"  ok {msg}", GREEN) if good else c(f"  ! {msg}", AMBER))
    if not good:
        print("    (you can still run with  --backend baseline  to demo the pipeline without a model)")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="causelyx", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"causelyx {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fix", help="locate, repair, verify and explain a bug")
    f.add_argument("repo")
    g = f.add_mutually_exclusive_group(required=True)
    g.add_argument("--bug", help="bug report text")
    g.add_argument("--bug-file", help="file containing the bug report")
    f.add_argument("--sandbox", action="store_true", help="work on a temporary copy of the repository")
    f.add_argument("--json", help="write the full report as JSON")
    f.add_argument("--markdown", help="write the report as Markdown")
    _add_common(f)
    f.set_defaults(func=cmd_fix)

    l = sub.add_parser("localize", help="show the call-aware shortlist only (no model)")
    l.add_argument("repo")
    l.add_argument("--bug", required=True)
    _add_common(l)
    l.set_defaults(func=cmd_localize)

    s = sub.add_parser("serve", help="start the web dashboard")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true")
    s.set_defaults(func=cmd_serve)

    b = sub.add_parser("bench", help="run the evaluation on the bug dataset")
    b.add_argument("--cases", default="evaluation/cases")
    b.add_argument("--only", nargs="*", help="case ids to run")
    b.add_argument("--repeats", type=int, default=1)
    b.add_argument("--out", default="", help="result file (default: evaluation/results/<backend>-<time>.json)")
    b.add_argument("--localization-only", action="store_true",
                   help="ablation of the localization stage only (no model, instant)")
    _add_common(b)
    b.set_defaults(func=cmd_bench)

    d = sub.add_parser("doctor", help="check Python, pytest and the model server")
    d.add_argument("--model", default=DEFAULT_MODEL)
    d.add_argument("--host", default=DEFAULT_HOST)
    d.set_defaults(func=cmd_doctor)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
