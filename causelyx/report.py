"""Report and Diff Output (spec element 134)."""
from __future__ import annotations

import difflib
from typing import List

from .models import RunReport

STATUS_TEXT = {
    "verified": "VERIFIED FIX - every test passes",
    "not_fixed": "NO VERIFIED FIX - repository left unchanged",
    "could_not_run": "COULD NOT RUN - repository left unchanged",
}


def unified_diff(original: str, replacement: str, file: str = "") -> str:
    a = original.splitlines()
    b = replacement.splitlines()
    lines = list(difflib.unified_diff(a, b, f"a/{file}", f"b/{file}", lineterm="", n=3))
    return "\n".join(lines)


def to_markdown(r: RunReport) -> str:
    out: List[str] = []
    out.append(f"# Causelyx report - {STATUS_TEXT.get(r.status, r.status)}\n")
    out.append(f"- **Repository:** `{r.repo}`")
    out.append(f"- **Backend:** {r.backend} ({r.model})")
    out.append(f"- **Bug report:** {r.bug_report.strip()}")
    out.append(f"- **Outcome:** {r.message}")
    if r.baseline:
        out.append(f"- **Baseline tests:** {r.baseline.failed} failed, {r.baseline.passed} passed")
    if r.final:
        out.append(f"- **Final tests:** {r.final.failed} failed, {r.final.passed} passed")
    out.append(f"- **Time:** {r.total_seconds:.1f}s - **Tokens:** {r.tokens_total} "
               f"(in {r.tokens_in} / out {r.tokens_out})")
    if r.repo_tokens_est:
        out.append(f"- **Context shown to model:** {r.tokens_in} of ~{r.repo_tokens_est} tokens in the repository")
    if r.selected:
        out.append(f"\n## Localized to\n`{r.selected['file']}` - `{r.selected['qualname']}` "
                   f"(lines {r.selected['start']}-{r.selected['end']})")
        if r.rerank_reason:
            out.append(f"\n> {r.rerank_reason}")
    if r.attempts:
        out.append("\n## Attempts")
        for a in r.attempts:
            out.append(f"{a.number}. `{a.unit_name}` - **{a.status}** - {a.note}")
    if r.diff:
        out.append("\n## Fix\n```diff\n" + r.diff + "\n```")
    if r.root_cause:
        rc = r.root_cause
        out.append("\n## Root cause")
        if rc.category:
            out.append(f"**Category:** {rc.category}" + (f" - {rc.change_kind}" if rc.change_kind else ""))
        out.append(f"\n{rc.summary}\n\n**Why the test failed:** {rc.why_tests_failed}\n\n**Prevention:** {rc.prevention}")
    return "\n".join(out) + "\n"
