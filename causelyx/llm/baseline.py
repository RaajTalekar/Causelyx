"""Rule-based baseline backend (NOT a language model).

Implements the same ``LLMBackend`` interface using the mutation engine, so the
complete pipeline - localization, patch application, test-gated acceptance,
rollback, retries, root-cause analysis - can run with no model at all.

Why it exists
  * a reference point: the evaluation shows how much a real LLM adds over blind
    mutation (research question for the report);
  * a safety net for demos: if Ollama is down the panel still sees the whole
    pipeline working. The dashboard labels this backend clearly.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

from ..localize.retriever import extract_keywords, stem, unit_stems
from ..models import FunctionUnit
from ..prompts import SELECT_SYSTEM
from ..rootcause import heuristic_explanation
from .base import Completion, LLMBackend, TokenCallback
from .mutator import generate_mutants

_CAND_RE = re.compile(r"^### \[(\d+)\] (.+?) :: (.+?) \(lines (\d+)-(\d+)\)\n```python\n(.*?)\n```",
                      re.S | re.M)


class BaselineBackend(LLMBackend):
    name = "baseline"
    is_llm = False
    local = True

    def __init__(self, cfg) -> None:
        super().__init__(cfg)
        self.cfg.model = "rule-based-mutation"

    def label(self) -> str:
        return "baseline:rule-based (no LLM)"

    def available(self) -> Tuple[bool, str]:
        return True, "Rule-based baseline - no model required"

    # ------------------------------------------------------------------------------------
    def complete(self, system: str, prompt: str, max_tokens: int = 768,
                 on_token: Optional[TokenCallback] = None) -> Completion:
        if "TASK: SELECT_UNIT" in system:
            text = self._select(prompt)
        elif "TASK: REPAIR_FUNCTION" in system:
            text = self._repair(prompt)
        elif "TASK: EXPLAIN_FIX" in system:
            text = self._explain(prompt)
        else:
            text = ""
        if on_token:
            on_token(text)
        return Completion(text, 0, 0, self.model, 0.0)

    # -- select -----------------------------------------------------------------------------
    def _select(self, prompt: str) -> str:
        report = prompt.split("BUG REPORT:\n", 1)[1].split("\n\nCANDIDATES:", 1)[0]
        kws = extract_keywords(report)
        best, best_score = 1, -1e9
        for m in _CAND_RE.finditer(prompt):
            idx, file, qual, a, b, src = m.groups()
            unit = FunctionUnit(uid=f"{file}::{qual}", name=qual.split(".")[-1], qualname=qual,
                                file=file, start=int(a), end=int(b), source=src)
            stems = unit_stems(unit)
            overlap = sum(1 for k in kws if stem(k) in stems)
            has_sites = 0.5 if generate_mutants(src) else -2.0
            score = overlap + has_sites
            if score > best_score:
                best, best_score = int(idx), score
        return ("INDEX: %d\nREASON: Highest keyword overlap with the bug report among candidates "
                "that contain repairable constructs (rule-based baseline, no model)." % best)

    # -- repair ---------------------------------------------------------------------------------
    def _repair(self, prompt: str) -> str:
        m = re.search(r"FUNCTION \(lines \d+-\d+\):\n```python\n(.*?)\n```", prompt, re.S)
        if not m:
            return ""
        code = m.group(1)
        k = re.search(r"UNIT_ATTEMPT:\s*(\d+)", prompt)
        n = int(k.group(1)) if k else 1
        mutants = generate_mutants(code)
        if n - 1 < len(mutants):
            return "```python\n" + mutants[n - 1].source.rstrip("\n") + "\n```"
        return "```python\n" + code + "\n```"          # nothing left to try -> unchanged

    # -- explain --------------------------------------------------------------------------------------
    def _explain(self, prompt: str) -> str:
        orig = re.search(r"ORIGINAL \(buggy\):\n```python\n(.*?)\n```", prompt, re.S)
        fixed = re.search(r"FIXED \(verified\):\n```python\n(.*?)\n```", prompt, re.S)
        if not orig or not fixed:
            return ""
        name = re.search(r"def\s+(\w+)", fixed.group(1))
        rc = heuristic_explanation("", name.group(1) if name else "the function",
                                   orig.group(1), fixed.group(1))
        return (f"ROOT CAUSE: {rc.summary}\nWHY TESTS FAILED: {rc.why_tests_failed}\n"
                f"PREVENTION: {rc.prevention}")
