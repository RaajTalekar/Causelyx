"""Patch Generator (spec element 120)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from ..llm.base import Completion, LLMBackend
from ..models import FunctionUnit
from ..prompts import REPAIR_SYSTEM, build_repair_prompt
from ..tokens import TokenLedger
from .normaliser import NormaliseError, normalise


@dataclass
class GenResult:
    replacement: str = ""
    raw: str = ""
    error: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0


class PatchGenerator:
    def __init__(self, backend: LLMBackend, cfg) -> None:
        self.backend = backend
        self.cfg = cfg

    def generate(self, bug_report: str, unit: FunctionUnit, attempt: int, unit_attempt: int,
                 ledger: TokenLedger, previous: Optional[Tuple[str, str]] = None,
                 evidence: Optional[str] = None, context: Optional[str] = None,
                 on_token: Optional[Callable[[str], None]] = None) -> GenResult:
        prompt = build_repair_prompt(bug_report, unit, attempt, self.cfg.max_attempts,
                                     unit_attempt, previous, evidence, context)
        comp: Completion = self.backend.complete(REPAIR_SYSTEM, prompt,
                                                 self.cfg.max_output_tokens, on_token)
        ledger.add("repair", comp.tokens_in, comp.tokens_out)
        res = GenResult(raw=comp.text, tokens_in=comp.tokens_in, tokens_out=comp.tokens_out,
                        seconds=comp.seconds)
        try:
            res.replacement = normalise(comp.text, unit)
        except NormaliseError as exc:
            res.error = str(exc)
        return res
