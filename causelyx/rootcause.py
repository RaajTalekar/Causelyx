"""Root-cause analysis (Phase II).

After a fix is *verified*, Causelyx explains **why the bug happened**:

1. ``classify_change`` inspects the token-level difference between the buggy and
   the fixed function and assigns a defect category deterministically (no LLM).
2. The language model is asked to write a short explanation grounded in the
   bug report, the diff and the failing-test output.
3. If the model cannot be reached or replies in an unusable way, a template
   explanation built from the classification is used instead.
"""
from __future__ import annotations

import difflib
import io
import re
import textwrap
import tokenize
from typing import List, Tuple

from .models import RootCause

CATEGORY_LABELS = {
    "off-by-one": "Off-by-one error",
    "boundary-condition": "Boundary condition error",
    "wrong-comparison": "Wrong comparison",
    "wrong-operator": "Wrong arithmetic operator",
    "wrong-boolean-operator": "Wrong boolean operator",
    "wrong-constant": "Wrong constant / magic number",
    "wrong-variable": "Wrong variable used",
    "sort-order": "Wrong sort order",
    "case-sensitivity": "Case sensitivity",
    "shared-state-mutation": "Unintended mutation of shared state",
    "missing-edge-case": "Missing edge-case handling",
    "missing-logic": "Missing logic",
    "extra-logic": "Redundant / incorrect extra logic",
    "logic-error": "General logic error",
}

PREVENTION = {
    "off-by-one": "Write boundary tests for the first and last element, and prefer inclusive/exclusive range helpers with clear names.",
    "boundary-condition": "Add a test exactly at the boundary value (e.g. age == 18) so that < vs <= mistakes are caught immediately.",
    "wrong-comparison": "Name the condition (e.g. `is_adult`) and test both sides of it.",
    "wrong-operator": "Cover the formula with a table of known input/output pairs.",
    "wrong-boolean-operator": "Test each combination of the conditions joined by and/or.",
    "wrong-constant": "Replace magic numbers with named constants and cover them with a known-value test.",
    "wrong-variable": "Use more distinctive variable names and run a linter for unused variables.",
    "sort-order": "State the expected order in the docstring and assert on the first element in a test.",
    "case-sensitivity": "Normalise input (lower/casefold) at one entry point and test mixed-case input.",
    "shared-state-mutation": "Never mutate arguments; copy at the function boundary and assert the input is unchanged in a test.",
    "missing-edge-case": "Add tests for empty, zero and None inputs for every public function.",
    "missing-logic": "Derive test cases from the written requirement, not only from the implementation.",
    "extra-logic": "Delete code that the requirement does not mention and keep functions small.",
    "logic-error": "Add a regression test that reproduces the reported symptom before fixing.",
}

_CMP = {"<", "<=", ">", ">=", "==", "!="}
_ARITH = {"+", "-", "*", "/", "//", "%", "**"}
_SKIP = {tokenize.NEWLINE, tokenize.NL, tokenize.INDENT, tokenize.DEDENT,
         tokenize.COMMENT, tokenize.ENDMARKER}


def _tokens(code: str) -> List[str]:
    code = textwrap.dedent(code)
    try:
        toks = [t.string for t in tokenize.generate_tokens(io.StringIO(code).readline)
                if t.type not in _SKIP]
        return toks
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return re.findall(r"\w+|//|\*\*|[<>=!]=|\S", code)


def _is_num(s: str) -> bool:
    return bool(re.fullmatch(r"-?\d+(\.\d+)?", s))


def classify_change(original: str, fixed: str) -> Tuple[str, str]:
    """Return (category, human-readable description of the edit)."""
    a, b = _tokens(original), _tokens(fixed)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    cats: List[Tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        old, new = a[i1:i2], b[j1:j2]
        old_s, new_s = " ".join(old), " ".join(new)
        if tag == "replace":
            if len(old) == 1 and len(new) == 1:
                o, n = old[0], new[0]
                if o in _CMP and n in _CMP:
                    cat = "boundary-condition" if o.rstrip("=") == n.rstrip("=") else "wrong-comparison"
                    cats.append((cat, f"changed comparison `{o}` to `{n}`"))
                elif o in _ARITH and n in _ARITH:
                    cats.append(("wrong-operator", f"changed operator `{o}` to `{n}`"))
                elif o in ("and", "or") and n in ("and", "or"):
                    cats.append(("wrong-boolean-operator", f"changed `{o}` to `{n}`"))
                elif _is_num(o) and _is_num(n):
                    diff = abs(float(o) - float(n))
                    cats.append(("off-by-one" if diff == 1 else "wrong-constant",
                                 f"changed constant {o} to {n}"))
                elif o in ("True", "False") and n in ("True", "False"):
                    cats.append(("logic-error", f"flipped {o} to {n}"))
                elif o.isidentifier() and n.isidentifier():
                    cats.append(("wrong-variable", f"replaced `{o}` with `{n}`"))
                elif o[:1] in "'\"" and n[:1] in "'\"":
                    cats.append(("wrong-constant", f"changed literal {o} to {n}"))
                else:
                    cats.append(("logic-error", f"replaced `{o}` with `{n}`"))
            else:
                cats.append(("logic-error", f"rewrote `{old_s}` as `{new_s}`"))
        elif tag == "delete":
            if len(old) == 2 and old[0] in ("+", "-") and _is_num(old[1]) and old[1] in ("1", "1.0"):
                cats.append(("off-by-one", f"removed the stray `{old_s}` adjustment"))
            else:
                cats.append(("extra-logic", f"removed `{old_s}`"))
        elif tag == "insert":
            low = new_s.lower()
            if "reverse" in low:
                cats.append(("sort-order", "added reverse=True so the order is descending"))
            elif any(k in low for k in (".lower", ".upper", "casefold")):
                cats.append(("case-sensitivity", "normalised the case of the input"))
            elif any(k in low for k in (".copy", "deepcopy", "dict (", "list (", "[ : ]")):
                cats.append(("shared-state-mutation", "copy the input instead of mutating it"))
            elif new_s.strip() in ("+ 1", "- 1") or re.fullmatch(r"[+-] 1", new_s.strip()):
                cats.append(("off-by-one", f"added `{new_s}` to correct the bound"))
            elif any(k in low.split() for k in ("if", "return", "raise", "none", "len", "not")) \
                    or "is none" in low:
                cats.append(("missing-edge-case", "added a guard / branch for a case that was not handled"))
            else:
                cats.append(("missing-logic", f"added `{new_s}`"))
    if not cats:
        return "logic-error", "no token-level change detected"
    specific = [c for c in cats if c[0] not in ("logic-error",)]
    pool = specific or cats
    # prefer the most informative category; join descriptions of all edits
    desc = "; ".join(d for _, d in cats[:3])
    return pool[0][0], desc


# --------------------------------------------------------------------------- #
# Prompt / parser
# --------------------------------------------------------------------------- #
EXPLAIN_SYSTEM = (
    "TASK: EXPLAIN_FIX\n"
    "You are a senior engineer writing a root-cause analysis for a bug that has "
    "just been fixed and verified by the project's tests. Be concrete and short. "
    "Reply in exactly this format and nothing else:\n"
    "ROOT CAUSE: <one or two sentences: what in the code was wrong and why it produced the reported symptom>\n"
    "WHY TESTS FAILED: <one sentence linking the failing test to the cause>\n"
    "PREVENTION: <one sentence on how to avoid this class of bug>"
)


def build_explain_prompt(bug_report: str, file: str, original: str, fixed: str,
                         diff: str, failing_tests: List[str], failure_output: str,
                         category_hint: str) -> str:
    tests = "\n".join(f"- {t}" for t in failing_tests[:6]) or "- (none recorded)"
    return (
        f"BUG REPORT:\n{bug_report.strip()}\n\n"
        f"FILE: {file}\n\n"
        f"ORIGINAL (buggy):\n```python\n{original}\n```\n\n"
        f"FIXED (verified):\n```python\n{fixed}\n```\n\n"
        f"DIFF:\n{diff[:1200]}\n\n"
        f"TESTS THAT FAILED BEFORE THE FIX:\n{tests}\n\n"
        f"FAILURE OUTPUT (truncated):\n{failure_output[:900]}\n\n"
        f"AUTOMATIC CLASSIFICATION OF THE EDIT: {category_hint}\n"
    )


def parse_explanation(text: str) -> RootCause:
    def grab(label: str) -> str:
        m = re.search(rf"{label}\s*:\s*(.+?)(?=\n[A-Z][A-Z ]{{4,}}:|\Z)", text, re.S | re.I)
        return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""

    return RootCause(
        summary=grab("ROOT CAUSE"),
        why_tests_failed=grab("WHY TESTS FAILED"),
        prevention=grab("PREVENTION"),
        raw=text,
    )


def heuristic_explanation(bug_report: str, unit_name: str, original: str, fixed: str) -> RootCause:
    cat, desc = classify_change(original, fixed)
    label = CATEGORY_LABELS.get(cat, cat)
    art = "an" if label[:1].lower() in "aeiou" else "a"
    summary = (f"`{unit_name}` contained {art} {label.lower()}: the fix {desc}. "
               f"This is what produced the reported symptom.")
    return RootCause(
        summary=summary, category=cat, change_kind=desc,
        why_tests_failed=f"The failing test exercised `{unit_name}` with an input that hits this defect, "
                         f"so the actual result differed from the expected one.",
        prevention=PREVENTION.get(cat, PREVENTION["logic-error"]),
        source="heuristic",
    )
