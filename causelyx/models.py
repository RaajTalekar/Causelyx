"""Data models shared across Causelyx modules.

Everything that crosses a module boundary (or is streamed to the dashboard)
is a plain dataclass with a ``to_dict`` so it can be serialised to JSON.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional


# --------------------------------------------------------------------------- #
# Source-code units
# --------------------------------------------------------------------------- #
@dataclass
class FunctionUnit:
    """One function / method extracted from a (non-test) source file."""

    uid: str                  # stable id: "<file>::<qualname>"
    name: str                 # simple name, e.g. "late_fee"
    qualname: str             # e.g. "Cart.count"
    file: str                 # path relative to the repository root (posix)
    start: int                # first line (1-based, includes decorators)
    end: int                  # last line (1-based, inclusive)
    source: str               # exact source text of the unit
    calls: List[str] = field(default_factory=list)   # names called by the body
    # --- filled in by the retriever ---
    score: float = 0.0
    keyword_hits: List[str] = field(default_factory=list)
    test_signal: float = 0.0  # bonus from failing-test evidence
    origin: str = ""          # keyword | test | callee | fallback

    def brief(self) -> Dict:
        return {
            "uid": self.uid, "name": self.name, "qualname": self.qualname,
            "file": self.file, "start": self.start, "end": self.end,
            "score": self.score, "keyword_hits": self.keyword_hits,
            "test_signal": self.test_signal, "origin": self.origin,
        }

    def to_dict(self) -> Dict:
        d = self.brief()
        d["source"] = self.source
        d["calls"] = self.calls
        return d


# --------------------------------------------------------------------------- #
# Test execution
# --------------------------------------------------------------------------- #
@dataclass
class TestRun:
    """Outcome of one execution of the repository's test suite."""

    __test__ = False  # stop pytest from trying to collect this class

    exit_code: int = 0
    clean: bool = False             # result can be relied upon
    reason: str = ""                # why it is unclean (if it is)
    passed: int = 0
    failed: int = 0
    errors: int = 0
    total: int = 0
    failed_tests: List[str] = field(default_factory=list)
    frames: List[Dict] = field(default_factory=list)     # traceback frames
    duration: float = 0.0
    output: str = ""
    runner: str = "pytest"

    @property
    def all_passed(self) -> bool:
        return self.clean and self.failed == 0 and self.errors == 0 and self.passed > 0

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["all_passed"] = self.all_passed
        return d


# --------------------------------------------------------------------------- #
# Repair
# --------------------------------------------------------------------------- #
@dataclass
class PatchRecord:
    file: str
    original: str
    replacement: str
    start: int
    end: int
    unit_uid: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class Attempt:
    number: int
    unit_uid: str
    unit_name: str
    status: str = "pending"      # accepted | rejected | not_applied | conflict
    note: str = ""
    replacement: str = ""
    diff: str = ""
    test_run: Optional[TestRun] = None
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "number": self.number, "unit_uid": self.unit_uid,
            "unit_name": self.unit_name, "status": self.status,
            "note": self.note, "replacement": self.replacement,
            "diff": self.diff,
            "test_run": self.test_run.to_dict() if self.test_run else None,
            "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
            "seconds": round(self.seconds, 2),
        }


@dataclass
class RootCause:
    summary: str = ""
    category: str = ""            # heuristic category from the AST diff
    change_kind: str = ""         # e.g. "comparison operator"
    why_tests_failed: str = ""
    prevention: str = ""
    source: str = "llm"           # llm | heuristic
    raw: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class RunReport:
    status: str = "could_not_run"    # verified | not_fixed | could_not_run
    message: str = ""
    repo: str = ""
    bug_report: str = ""
    backend: str = ""
    model: str = ""
    selected: Optional[Dict] = None
    shortlist: List[Dict] = field(default_factory=list)
    units_total: int = 0
    repo_tokens_est: int = 0
    attempts: List[Attempt] = field(default_factory=list)
    baseline: Optional[TestRun] = None
    final: Optional[TestRun] = None
    diff: str = ""
    patch: Optional[PatchRecord] = None
    root_cause: Optional[RootCause] = None
    tokens: Dict[str, Dict[str, int]] = field(default_factory=dict)
    stage_seconds: Dict[str, float] = field(default_factory=dict)
    total_seconds: float = 0.0
    repo_state: str = "unchanged"    # unchanged | modified
    rerank_reason: str = ""
    config: Dict = field(default_factory=dict)

    # -- helpers -------------------------------------------------------------
    @property
    def tokens_in(self) -> int:
        return sum(v.get("in", 0) for v in self.tokens.values())

    @property
    def tokens_out(self) -> int:
        return sum(v.get("out", 0) for v in self.tokens.values())

    @property
    def tokens_total(self) -> int:
        return self.tokens_in + self.tokens_out

    def to_dict(self) -> Dict:
        return {
            "status": self.status, "message": self.message, "repo": self.repo,
            "bug_report": self.bug_report, "backend": self.backend,
            "model": self.model, "selected": self.selected,
            "shortlist": self.shortlist, "units_total": self.units_total,
            "repo_tokens_est": self.repo_tokens_est,
            "attempts": [a.to_dict() for a in self.attempts],
            "baseline": self.baseline.to_dict() if self.baseline else None,
            "final": self.final.to_dict() if self.final else None,
            "diff": self.diff,
            "patch": self.patch.to_dict() if self.patch else None,
            "root_cause": self.root_cause.to_dict() if self.root_cause else None,
            "tokens": self.tokens,
            "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
            "tokens_total": self.tokens_total,
            "stage_seconds": {k: round(v, 2) for k, v in self.stage_seconds.items()},
            "total_seconds": round(self.total_seconds, 2),
            "repo_state": self.repo_state, "rerank_reason": self.rerank_reason,
            "config": self.config,
        }
