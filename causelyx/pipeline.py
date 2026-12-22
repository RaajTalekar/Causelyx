"""Pipeline Orchestrator (spec element 104, FIG. 2A / 2B).

Input -> Localize -> Repair -> Verify -> Output, with the safety gates from the
specification:

  * backend unreachable          -> stop before the repository is touched
  * baseline unclean / no failure -> stop before any model is invoked (S206-S209)
  * empty shortlist               -> stop without invoking the model
  * patch precondition fails      -> nothing is written
  * any unsuccessful attempt      -> original file restored from backup
  * unexpected error mid-attempt  -> original file restored (try/finally)

Every step emits an event (a plain dict) so the CLI and the web dashboard can
render the run live without the pipeline knowing about either.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from .config import Config
from .llm.base import LLMBackend, LLMError
from .llm.factory import make_backend
from .localize.reranker import LLMReRanker
from .localize.retriever import StaticAnalysisRetriever
from .models import Attempt, FunctionUnit, PatchRecord, RootCause, RunReport, TestRun
from .prompts import trim
from .repair.context import class_context
from .repair.applier import PatchApplier, PatchConflict
from .repair.generator import PatchGenerator
from .report import unified_diff
from .rootcause import (CATEGORY_LABELS, EXPLAIN_SYSTEM, build_explain_prompt, classify_change,
                        heuristic_explanation, parse_explanation)
from .tokens import TokenLedger
from .verify import VerificationModule, failure_text

EventHandler = Callable[[Dict], None]


class Cancelled(Exception):
    pass


class _TokenStreamer:
    """Coalesces streamed model tokens into small chunks before emitting."""

    def __init__(self, emit: Callable[..., None], stage: str, attempt: int = 0) -> None:
        self.emit, self.stage, self.attempt = emit, stage, attempt
        self.buf, self.last = "", time.time()

    def __call__(self, piece: str) -> None:
        self.buf += piece
        if len(self.buf) >= 24 or time.time() - self.last > 0.08:
            self.flush()

    def flush(self) -> None:
        if self.buf:
            self.emit("llm_token", stage=self.stage, attempt=self.attempt, text=self.buf)
            self.buf, self.last = "", time.time()


class Pipeline:
    def __init__(self, cfg: Config, backend: Optional[LLMBackend] = None,
                 on_event: Optional[EventHandler] = None,
                 cancel: Optional[threading.Event] = None) -> None:
        self.cfg = cfg
        self.backend = backend or make_backend(cfg)
        self.on_event = on_event
        self.cancel = cancel or threading.Event()
        self._t0 = time.time()
        self._timers: Dict[str, float] = {}

    # ------------------------------------------------------------------ events ----
    def emit(self, type_: str, **data) -> None:
        if self.on_event:
            try:
                self.on_event({"type": type_, "t": round(time.time() - self._t0, 3), **data})
            except Exception:           # noqa: BLE001 - a broken listener must not break a run
                pass

    def _check_cancel(self) -> None:
        if self.cancel.is_set():
            raise Cancelled()

    def _time(self, key: str, seconds: float) -> None:
        self._timers[key] = self._timers.get(key, 0.0) + seconds

    # --------------------------------------------------------------------- run ----
    def run(self, repo: str, bug_report: str) -> RunReport:
        self._t0 = time.time()
        self._timers = {}
        cfg, backend = self.cfg, self.backend
        r = RunReport(repo=repo, bug_report=bug_report, backend=backend.name,
                      model=backend.model, config=cfg.to_dict())
        ledger = TokenLedger()
        root = os.path.abspath(repo)
        self.emit("run_start", repo=repo, bug_report=bug_report, backend=backend.name,
                  model=backend.model, label=backend.label(), is_llm=backend.is_llm,
                  local=backend.local, config=cfg.to_dict())
        try:
            self._run(r, root, bug_report, ledger)
        except Cancelled:
            r.status, r.message = "could_not_run", "Run cancelled."
        except Exception as exc:        # noqa: BLE001 - last-resort guard, repo is restored in _run
            r.status = "could_not_run"
            r.message = f"Unexpected error: {type(exc).__name__}: {exc}"
        r.tokens = ledger.to_dict()
        r.total_seconds = time.time() - self._t0
        r.stage_seconds = dict(self._timers)
        r.repo_state = "modified" if r.status == "verified" else "unchanged"
        if r.status != "verified" and not r.message:
            r.message = "No verified fix."
        self.emit("run_end", report=r.to_dict())
        return r

    # ------------------------------------------------------------------ stages ----
    def _stage(self, name: str, state: str, **info) -> None:
        self.emit("stage", stage=name, state=state, **info)

    def _abort(self, r: RunReport, msg: str, stage: str) -> None:
        r.status, r.message = "could_not_run", msg
        self._stage(stage, "failed", message=msg)

    def _run(self, r: RunReport, root: str, bug_report: str, ledger: TokenLedger) -> None:
        cfg, backend = self.cfg, self.backend

        # ---- 1. input -------------------------------------------------------------
        self._stage("input", "running")
        if not os.path.isdir(root):
            return self._abort(r, f"Repository path does not exist: {root}", "input")
        if not bug_report.strip():
            return self._abort(r, "The bug report is empty.", "input")
        ok, msg = backend.available()
        if not ok:
            return self._abort(r, msg, "input")
        self._stage("input", "done", message=msg)
        self._check_cancel()

        # ---- baseline test run (S204-S209) ------------------------------------------
        verifier = VerificationModule(root, cfg)
        self._stage("verify", "running", phase="baseline")
        base = verifier.run()
        self._time("baseline_tests", base.duration)
        r.baseline = base
        self.emit("baseline", test_run=base.to_dict(), runner=verifier.runner())
        if not base.clean:
            return self._abort(r, f"A fix cannot be verified: the baseline test run is unreliable "
                                  f"({base.reason}).", "verify")
        ignore = set(cfg.known_failing)
        if cfg.acceptance == "regression" and not (set(base.failed_tests) - ignore):
            return self._abort(r, "Every failing test is listed as a known unrelated failure - there is "
                                  "no target test to fix.", "verify")
        if base.failed + base.errors == 0:
            return self._abort(r, "All tests already pass - there is no failing test against which "
                                  "a fix could be verified.", "verify")
        self._stage("verify", "idle", phase="baseline-done",
                    failing=base.failed + base.errors, passing=base.passed)
        self._check_cancel()

        # ---- 2. localization ---------------------------------------------------------------
        self._stage("localize", "running")
        t = time.time()
        loc = StaticAnalysisRetriever(cfg).localize(root, bug_report, base)
        self._time("retrieval", time.time() - t)
        r.units_total, r.repo_tokens_est = loc.units_total, loc.repo_tokens_est
        self.emit("index", files_total=loc.files_total, units_total=loc.units_total,
                  repo_tokens_est=loc.repo_tokens_est, keywords=loc.keywords,
                  units=[u.brief() for u in loc.all_units],
                  signal=loc.signal.summary() if loc.signal else None)
        if not loc.shortlist:
            return self._abort(r, loc.empty_reason or "Localization produced no candidates.", "localize")
        r.shortlist = loc.shortlist_brief()
        self.emit("shortlist", units=[u.to_dict() for u in loc.shortlist], fallback=loc.fallback,
                  ranked_count=len(loc.ranked))
        self._check_cancel()

        streamer = _TokenStreamer(self.emit, "localize")
        t = time.time()
        pick = LLMReRanker(backend, cfg).select(bug_report, loc.shortlist, ledger, streamer)
        streamer.flush()
        self._time("rerank", time.time() - t)
        r.rerank_reason = pick.reason
        r.selected = pick.unit.brief()
        self.emit("selected", unit=pick.unit.brief(), reason=pick.reason,
                  llm_used=pick.llm_used, parsed_ok=pick.parsed_ok)
        self._stage("localize", "done", selected=pick.unit.qualname)
        self._check_cancel()

        # ---- 3 + 4. repair / verify loop (S218-S236) ------------------------------------------
        order: List[FunctionUnit] = [pick.unit] + [u for u in loc.shortlist if u.uid != pick.unit.uid]
        applier = PatchApplier(root)
        generator = PatchGenerator(backend, cfg)
        fails: Dict[str, int] = {}
        cur = 0
        last_replacement: Optional[str] = None
        last_run: Optional[TestRun] = None
        last_unit: Optional[str] = None
        accepted: Optional[Tuple[Attempt, PatchRecord, TestRun, FunctionUnit]] = None
        base_failing = set(base.failed_tests)

        try:
            for n in range(1, cfg.max_attempts + 1):
                self._check_cancel()
                unit = order[cur]
                unit_attempt = fails.get(unit.uid, 0) + 1
                att = Attempt(number=n, unit_uid=unit.uid, unit_name=unit.qualname)
                r.attempts.append(att)
                self._stage("repair", "running", attempt=n)
                self.emit("attempt_start", number=n, max=cfg.max_attempts, unit=unit.brief(),
                          unit_attempt=unit_attempt)

                previous = None
                if cfg.feedback_on_retry and unit_attempt > 1 and last_replacement and last_run \
                        and last_unit == unit.uid:
                    previous = (last_replacement, failure_text(last_run))
                evidence = failure_text(base) if cfg.evidence_first_attempt else None
                context = class_context(root, unit) if cfg.class_context else None

                streamer = _TokenStreamer(self.emit, "repair", n)
                t = time.time()
                try:
                    gen = generator.generate(bug_report, unit, n, unit_attempt, ledger,
                                             previous, evidence, context, streamer)
                except LLMError as exc:
                    streamer.flush()
                    att.status, att.note = "error", f"Model call failed: {exc}"
                    r.message = att.note
                    self.emit("attempt_end", attempt=att.to_dict())
                    break
                streamer.flush()
                self._time("generation", time.time() - t)
                att.tokens_in, att.tokens_out, att.seconds = gen.tokens_in, gen.tokens_out, gen.seconds

                def reject(status: str, note: str) -> None:
                    nonlocal cur
                    att.status, att.note = status, note
                    fails[unit.uid] = fails.get(unit.uid, 0) + 1
                    self.emit("attempt_end", attempt=att.to_dict())
                    if fails[unit.uid] >= cfg.switch_unit_after and cur + 1 < len(order):
                        # the fault is often in something the failed unit calls: try those first
                        rest = order[cur + 1:]
                        order[cur + 1:] = [u for u in rest if u.name in unit.calls] + \
                                          [u for u in rest if u.name not in unit.calls]
                        cur += 1
                        self.emit("switch_unit", to=order[cur].brief(),
                                  reason=f"{fails[unit.uid]} failed attempts on {unit.qualname}")

                if gen.error:
                    reject("not_applied", f"The model reply was unusable: {gen.error}")
                    continue
                if gen.replacement.strip() == unit.source.strip():
                    att.replacement = gen.replacement
                    reject("not_applied", "The model returned the function unchanged.")
                    continue

                patch = PatchRecord(file=unit.file, original=unit.source, replacement=gen.replacement,
                                    start=unit.start, end=unit.end, unit_uid=unit.uid)
                att.replacement = gen.replacement
                att.diff = unified_diff(unit.source, gen.replacement, unit.file)
                self.emit("patch", attempt=n, diff=att.diff, original=unit.source,
                          replacement=gen.replacement, file=unit.file, start=unit.start, end=unit.end)

                try:
                    applier.apply(patch)
                except PatchConflict as exc:
                    att.status, att.note = "conflict", str(exc)
                    r.message = str(exc)
                    self.emit("attempt_end", attempt=att.to_dict())
                    break

                self._stage("verify", "running", phase="attempt", attempt=n)
                try:
                    run = verifier.run()
                except BaseException:
                    applier.restore()
                    raise
                self._time("verification", run.duration)
                att.test_run = run

                if cfg.acceptance == "regression":
                    now_failing = set(run.failed_tests)
                    target = base_failing - ignore
                    ok_fix = run.clean and run.passed > 0 and not (now_failing & target) \
                        and now_failing <= base_failing
                elif cfg.strict_acceptance:
                    ok_fix = run.clean and run.failed == 0 and run.errors == 0 and run.passed > 0
                else:
                    now_failing = set(run.failed_tests)
                    ok_fix = run.clean and now_failing <= base_failing and \
                        len(now_failing) < len(base_failing)
                self.emit("verify_result", attempt=n, accepted=ok_fix, test_run=run.to_dict(),
                          failure_text=failure_text(run))
                if ok_fix:
                    left = run.failed + run.errors
                    att.status = "accepted"
                    att.note = (f"All {run.passed} tests pass." if not left else
                                f"Target tests pass, no new failures ({left} unrelated test(s) fail as before).")
                    applier.discard()
                    accepted = (att, patch, run, unit)
                    self.emit("attempt_end", attempt=att.to_dict())
                    break

                applier.restore()
                if not run.clean:
                    note = f"Unclean test run ({run.reason}) - rolled back."
                else:
                    note = (f"{run.failed + run.errors} test(s) still failing "
                            f"(was {base.failed + base.errors}) - rolled back.")
                last_replacement, last_run, last_unit = gen.replacement, run, unit.uid
                self.emit("rollback", attempt=n, file=unit.file)
                reject("rejected", note)
        finally:
            if accepted is None:
                applier.restore()
            applier.close()

        # ---- 5. output --------------------------------------------------------------------------------
        if accepted is None:
            self._stage("repair", "failed")
            self._stage("verify", "failed")
            if not r.message:
                r.message = (f"No verified fix after {len(r.attempts)} attempt(s). "
                             "The repository was left unchanged.")
            r.status = "not_fixed"
            return

        att, patch, run, unit = accepted
        r.status = "verified"
        r.patch, r.final = patch, run
        r.diff = att.diff
        r.selected = unit.brief()
        r.message = (f"Fixed {unit.qualname} in {unit.file} - {run.passed} tests pass "
                     f"after {len(r.attempts)} attempt(s).")
        self._stage("repair", "done")
        self._stage("verify", "done", passed=run.passed)
        self._stage("output", "running")
        if cfg.explain:
            r.root_cause = self._explain(r, patch, base, ledger)
            self.emit("root_cause", root_cause=r.root_cause.to_dict())
        self._stage("output", "done")

    # ---------------------------------------------------------------------- RCA ----
    def _explain(self, r: RunReport, patch: PatchRecord, base: TestRun, ledger: TokenLedger) -> RootCause:
        t = time.time()
        cat, desc = classify_change(patch.original, patch.replacement)
        unit_name = (r.selected or {}).get("qualname", "the function")
        fallback = heuristic_explanation(r.bug_report, unit_name, patch.original, patch.replacement)
        prompt = build_explain_prompt(r.bug_report, patch.file, patch.original, patch.replacement,
                                      r.diff, base.failed_tests, failure_text(base, 900),
                                      f"{CATEGORY_LABELS.get(cat, cat)} ({desc})")
        streamer = _TokenStreamer(self.emit, "explain")
        try:
            comp = self.backend.complete(EXPLAIN_SYSTEM, prompt, 300, streamer)
            streamer.flush()
            ledger.add("explain", comp.tokens_in, comp.tokens_out)
            rc = parse_explanation(comp.text)
            rc.source = "llm" if self.backend.is_llm else "heuristic"
        except LLMError:
            streamer.flush()
            rc = RootCause(source="heuristic")
        if not rc.summary:
            rc.summary, rc.source = fallback.summary, "heuristic"
        if not rc.why_tests_failed:
            rc.why_tests_failed = fallback.why_tests_failed
        if not rc.prevention:
            rc.prevention = fallback.prevention
        rc.category, rc.change_kind = cat, desc
        self._time("explain", time.time() - t)
        return rc


# --------------------------------------------------------------------------- #
# sandbox helper
# --------------------------------------------------------------------------- #
_IGNORE = shutil.ignore_patterns(".git", ".hg", "venv", ".venv", "__pycache__", "node_modules",
                                 ".pytest_cache", ".causelyx", "*.pyc")


def sandbox_copy(repo: str) -> Tuple[str, Callable[[], None]]:
    """Copy a repository to a temp dir; returns (path, cleanup)."""
    tmp = tempfile.mkdtemp(prefix="causelyx-sandbox-")
    dest = os.path.join(tmp, os.path.basename(os.path.abspath(repo)) or "repo")
    shutil.copytree(repo, dest, ignore=_IGNORE)
    return dest, lambda: shutil.rmtree(tmp, ignore_errors=True)
