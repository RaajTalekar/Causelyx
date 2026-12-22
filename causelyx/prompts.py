"""Prompt templates and reply parsers.

Kept in one place so the format the model is asked for and the format the
parser expects can never drift apart.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

from .models import FunctionUnit

# --------------------------------------------------------------------------- #
# Stage 1 - LLM Re-Ranker (spec section 6)
# --------------------------------------------------------------------------- #
SELECT_SYSTEM = (
    "TASK: SELECT_UNIT\n"
    "You are a code-localization assistant. You are given a bug report and a "
    "numbered list of candidate Python functions from one repository. Choose the "
    "ONE function that most likely contains the bug. Note that the faulty code is "
    "sometimes a helper function that the matching function merely calls. "
    "Reply in exactly this format and nothing else:\n"
    "INDEX: <number>\n"
    "REASON: <one sentence>"
)


def build_select_prompt(bug_report: str, units: List[FunctionUnit], truncate: int) -> str:
    blocks = []
    for i, u in enumerate(units, 1):
        src = u.source if len(u.source) <= truncate else u.source[:truncate] + "\n    ..."
        blocks.append(f"### [{i}] {u.file} :: {u.qualname} (lines {u.start}-{u.end})\n"
                      f"```python\n{src}\n```")
    return (f"BUG REPORT:\n{bug_report.strip()}\n\nCANDIDATES:\n" + "\n\n".join(blocks) +
            "\n\nWhich candidate most likely contains the bug?\n"
            "Reply exactly:\nINDEX: <number>\nREASON: <one sentence>")


def parse_select_reply(text: str, n: int) -> Tuple[Optional[int], str]:
    """Return (zero-based index or None, reason)."""
    idx: Optional[int] = None
    m = re.search(r"INDEX\s*[:=]?\s*\[?\s*(\d+)", text, re.I)
    if not m:
        m = re.match(r"\s*\[?(\d+)\]?\b", text)
    if not m:
        m = re.search(r"candidate\s*#?\[?(\d+)", text, re.I)
    if m:
        k = int(m.group(1))
        if 1 <= k <= n:
            idx = k - 1
    r = re.search(r"REASON\s*[:=]?\s*(.+)", text, re.I | re.S)
    reason = re.sub(r"\s+", " ", r.group(1)).strip() if r else ""
    return idx, reason[:300]


# --------------------------------------------------------------------------- #
# Stage 2 - Patch Generator (spec section 7)
# --------------------------------------------------------------------------- #
REPAIR_SYSTEM = (
    "TASK: REPAIR_FUNCTION\n"
    "You are an expert Python debugger. You are given a bug report and ONE function "
    "that contains the bug. Return ONLY the complete corrected function inside a single "
    "```python code block. Keep the function name and signature unless the bug report "
    "requires otherwise. Use failing-test output as evidence: compare expected and actual "
    "values, and make the smallest change that addresses the reported failure. If the "
    "function transforms a shell command, preserve its executable name, options, quoting, "
    "and arguments unless the bug report says to change them. Do not use fixed character "
    "offsets to remove a command name when executable names can vary; identify the command "
    "token and preserve the rest. Do not change unrelated behavior or edit tests. "
    "Do not return explanations, tests, imports or other functions."
)


def trim(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit // 2] + "\n...\n" + text[-limit // 2:]


def build_repair_prompt(bug_report: str, unit: FunctionUnit, attempt: int, max_attempts: int,
                        unit_attempt: int,
                        previous: Optional[Tuple[str, str]] = None,
                        evidence: Optional[str] = None,
                        context: Optional[str] = None) -> str:
    parts = [
        f"BUG REPORT:\n{bug_report.strip()}",
        f"FILE: {unit.file}\nFUNCTION (lines {unit.start}-{unit.end}):\n```python\n{unit.source}\n```",
    ]
    if context:
        parts.append("RELATED CODE FROM THE SAME CLASS (read-only - for understanding the data, "
                     f"do NOT return it):\n```python\n{context}\n```")
    if evidence:
        parts.append("FAILING TEST OUTPUT (use the expected-versus-actual values to infer "
                     "the behavior to correct; do not change the tests):\n"
                     f"{trim(evidence, 1200)}")
    if previous:
        code, output = previous
        parts.append("PREVIOUS ATTEMPT (rejected - the project's tests still fail):\n"
                     f"```python\n{code}\n```\nTEST OUTPUT AFTER THAT ATTEMPT:\n{trim(output, 1200)}\n"
                     "Do not repeat that fix; find what it missed.")
    parts.append(f"ATTEMPT: {attempt} of {max_attempts}\nUNIT_ATTEMPT: {unit_attempt}\n"
                 "Return only the corrected function in one ```python block.")
    return "\n\n".join(parts)
