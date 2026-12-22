"""Static-Analysis Retriever (spec element 114, FIG. 3).

Deterministic localisation that consumes **zero** language-model tokens:

* S302  enumerate non-test source files in a sorted, reproducible order
* S304  parse each file with ``ast`` and extract function / method units
* S306  extract keywords from the bug report (identifier-like, >= 3 chars)
* S308  score every unit by the number of keywords that occur in it
* S318  keep the top-K units
* S320-S324  append functions *called by* the top-N units (call-aware shortlist)
* S312-S316  bounded fallback when nothing matches

Phase-II extension (switchable, ``Config.use_test_signal``): evidence from the
baseline test run - functions called by the failing tests and functions that
appear in traceback frames receive a bonus.
"""
from __future__ import annotations

import ast
import io
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from ..models import FunctionUnit, TestRun

EXCLUDE_DIRS = {
    ".git", ".hg", ".svn", "venv", ".venv", "env", ".env", "__pycache__",
    "node_modules", "site-packages", ".tox", ".mypy_cache", ".pytest_cache",
    "build", "dist", ".idea", ".vscode", ".causelyx",
    # test directories are never candidates (spec: tests are ground truth)
    "tests", "test", "testing",
}

STOPWORDS = {
    "the", "and", "for", "are", "but", "not", "you", "all", "any", "can", "had",
    "her", "was", "one", "our", "out", "has", "have", "him", "his", "how", "its",
    "may", "new", "now", "old", "see", "two", "who", "did", "get", "got", "let",
    "say", "she", "too", "use", "that", "with", "this", "from", "they", "will",
    "would", "there", "their", "what", "when", "where", "which", "while", "should",
    "could", "about", "into", "than", "then", "them", "these", "those", "some",
    "such", "only", "just", "also", "very", "been", "being", "does", "doing",
    "done", "each", "even", "ever", "every", "instead", "always", "never",
    "returns", "return", "returned", "gets", "give", "gives", "given", "shows",
    "show", "shown", "wrong", "incorrect", "bug", "error", "issue", "problem",
    "expected", "actual", "actually", "result", "results", "function", "code",
    "told", "says", "seems", "using", "after", "before", "because", "still",
    "correct", "correctly", "properly", "works", "working", "broken", "fails",
    "fail", "failing", "unexpected", "but", "yet", "off", "own", "per",
}


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def is_test_file(name: str) -> bool:
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def split_lines(text: str) -> List[str]:
    """Split like Python's tokenizer does (\\n, \\r\\n, \\r), keeping line ends."""
    return io.StringIO(text, newline="").readlines()


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        return fh.read()


def stem(word: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if word.endswith(suf) and len(word) - len(suf) >= 3:
            return word[: -len(suf)]
    return word


def _ident_parts(ident: str) -> List[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", ident)
    return [p.lower() for p in spaced.split("_") if p]


def extract_keywords(bug_report: str) -> List[str]:
    """Identifier-like words >= 3 chars, lower-cased, stop-words removed (S306)."""
    out: List[str] = []
    seen: Set[str] = set()
    for word in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", bug_report):
        candidates = [word.lower()]
        parts = _ident_parts(word)
        if len(parts) > 1:
            candidates.extend(parts)
        for c in candidates:
            if len(c) >= 3 and c not in STOPWORDS and c not in seen:
                seen.add(c)
                out.append(c)
    return out


def unit_stems(unit: FunctionUnit) -> Set[str]:
    stems: Set[str] = set()
    text = unit.source + " " + unit.file.replace("/", " ").replace(".", " ")
    for ident in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text):
        low = ident.lower()
        stems.add(stem(low))
        for p in _ident_parts(ident):
            if len(p) >= 2:
                stems.add(stem(p))
    return stems


def name_stems(unit: FunctionUnit) -> Set[str]:
    return {stem(p) for p in _ident_parts(unit.name)}


def is_excluded_dir(name: str) -> bool:
    return name in EXCLUDE_DIRS or name.endswith(".egg-info")


def iter_source_files(root: str) -> List[str]:
    """Sorted, reproducible list of non-test ``.py`` files (relative, posix)."""
    found: List[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not is_excluded_dir(d))
        for fn in sorted(filenames):
            if fn.endswith(".py") and not is_test_file(fn):
                rel = os.path.relpath(os.path.join(dirpath, fn), root)
                found.append(rel.replace(os.sep, "/"))
    return sorted(found)


def _calls_of(node: ast.AST) -> List[str]:
    names: List[str] = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            f = sub.func
            if isinstance(f, ast.Name):
                names.append(f.id)
            elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) \
                    and f.value.id in ("self", "cls"):
                names.append(f.attr)
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def extract_units_from_text(text: str, rel: str) -> List[FunctionUnit]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []                                   # unparsable files are skipped
    lines = split_lines(text)
    units: List[FunctionUnit] = []

    def visit(body, prefix: str) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                end = node.end_lineno or node.lineno
                src = "".join(lines[start - 1:end]).rstrip("\r\n")
                qual = f"{prefix}{node.name}"
                units.append(FunctionUnit(
                    uid=f"{rel}::{qual}", name=node.name, qualname=qual, file=rel,
                    start=start, end=end, source=src, calls=_calls_of(node)))
            elif isinstance(node, ast.ClassDef):
                visit(node.body, f"{prefix}{node.name}.")

    visit(tree.body, "")
    return units


# --------------------------------------------------------------------------- #
# test-signal (Phase II)
# --------------------------------------------------------------------------- #
@dataclass
class TestSignal:
    __test__ = False
    called_names: Set[str] = field(default_factory=set)
    frames: List[Dict] = field(default_factory=list)
    failing: List[str] = field(default_factory=list)

    def summary(self) -> Dict:
        return {"failing_tests": self.failing,
                "names_called_by_failing_tests": sorted(self.called_names),
                "traceback_frames": self.frames[:8]}


def build_test_signal(root: str, baseline: Optional[TestRun]) -> TestSignal:
    sig = TestSignal()
    if not baseline:
        return sig
    sig.failing = list(baseline.failed_tests)
    sig.frames = [f for f in baseline.frames if not _frame_is_test(f.get("file", ""))]
    cache: Dict[str, Optional[ast.Module]] = {}
    for tid in baseline.failed_tests:
        parts = tid.split("::")
        if len(parts) < 2:
            continue
        rel, func = parts[0], re.sub(r"\[.*\]$", "", parts[-1])      # drop pytest parameter suffix
        path = os.path.join(root, rel.replace("/", os.sep))
        if rel not in cache:
            try:
                cache[rel] = ast.parse(read_text(path))
            except (OSError, SyntaxError, ValueError):
                cache[rel] = None
        tree = cache[rel]
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func:
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call):
                        f = sub.func
                        if isinstance(f, ast.Name):
                            sig.called_names.add(f.id)
                        elif isinstance(f, ast.Attribute):
                            sig.called_names.add(f.attr)
    return sig


def _frame_is_test(path: str) -> bool:
    base = os.path.basename(path)
    parts = set(path.replace("\\", "/").split("/"))
    return is_test_file(base) or bool(parts & {"tests", "test", "testing"})


# --------------------------------------------------------------------------- #
# result
# --------------------------------------------------------------------------- #
@dataclass
class LocalizationResult:
    keywords: List[str]
    units_total: int
    files_total: int
    repo_tokens_est: int
    ranked: List[FunctionUnit]            # all units with score > 0, best first
    shortlist: List[FunctionUnit]
    fallback: bool = False
    empty_reason: str = ""
    signal: Optional[TestSignal] = None
    all_units: List[FunctionUnit] = field(default_factory=list)

    def shortlist_brief(self) -> List[Dict]:
        return [u.brief() for u in self.shortlist]


# --------------------------------------------------------------------------- #
# retriever
# --------------------------------------------------------------------------- #
class StaticAnalysisRetriever:
    def __init__(self, cfg) -> None:
        self.cfg = cfg

    def index(self, root: str):
        files = iter_source_files(root)
        units: List[FunctionUnit] = []
        chars = 0
        for rel in files:
            text = read_text(os.path.join(root, rel.replace("/", os.sep)))
            chars += len(text)
            units.extend(extract_units_from_text(text, rel))
        return files, units, chars

    def localize(self, root: str, bug_report: str,
                 baseline: Optional[TestRun] = None) -> LocalizationResult:
        cfg = self.cfg
        files, units, chars = self.index(root)
        keywords = extract_keywords(bug_report)
        signal = build_test_signal(root, baseline) if cfg.use_test_signal else None

        by_name: Dict[str, List[FunctionUnit]] = {}
        for u in units:
            by_name.setdefault(u.name, []).append(u)

        # ---- S308 scoring ---------------------------------------------------------
        name_hit_count: Dict[str, int] = {}
        for u in units:
            u.score, u.test_signal, u.keyword_hits, u.origin = 0.0, 0.0, [], ""
            stems = unit_stems(u)
            nstems = name_stems(u)
            hits = [k for k in keywords if stem(k) in stems]
            u.keyword_hits = hits
            name_hit_count[u.uid] = sum(1 for k in hits if stem(k) in nstems)
            u.score = float(len(hits))
            if signal:
                bonus = 0.0
                if u.name in signal.called_names:
                    bonus += 2.0
                for fr in signal.frames:
                    if fr.get("file", "").replace("\\", "/").endswith(u.file) and \
                            u.start <= int(fr.get("line", 0)) <= u.end:
                        bonus += 3.0
                        break
                u.test_signal = bonus
                u.score += bonus
            if u.score > 0:
                u.origin = "keyword" if hits else "test"

        ranked = sorted(
            (u for u in units if u.score > 0),
            key=lambda u: (-u.score, -name_hit_count[u.uid], len(u.source), u.file, u.start))

        result = LocalizationResult(
            keywords=keywords, units_total=len(units), files_total=len(files),
            repo_tokens_est=int(chars / 4), ranked=ranked, shortlist=[],
            signal=signal, all_units=units)

        if not units:
            result.empty_reason = "No Python functions were found in the repository."
            return result

        # ---- fallback (S312-S316) --------------------------------------------------
        if not ranked:
            if len(units) <= cfg.fallback_limit:
                for u in units:
                    u.origin = "fallback"
                result.shortlist = list(units)
                result.fallback = True
            else:
                result.empty_reason = (
                    f"No function matches the bug report and the repository has "
                    f"{len(units)} functions (> fallback limit {cfg.fallback_limit}); "
                    "localization could not be narrowed.")
            return result

        # ---- S318 top-K ------------------------------------------------------------------
        shortlist = list(ranked[: cfg.top_k])
        in_list = {u.uid for u in shortlist}

        # ---- S320-S324 call-aware expansion ----------------------------------------------------
        if cfg.use_callee_expansion:
            added = 0
            for top in ranked[: cfg.callee_top_n]:
                for cname in top.calls:
                    for target in sorted(by_name.get(cname, []), key=lambda t: (t.file, t.start)):
                        if added >= cfg.callee_limit:
                            break
                        if target.uid in in_list or target.uid == top.uid:
                            continue
                        target.origin = "callee"
                        shortlist.append(target)
                        in_list.add(target.uid)
                        added += 1
        result.shortlist = shortlist
        return result
