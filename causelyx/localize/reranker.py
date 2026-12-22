"""LLM Re-Ranker (spec element 116).

Only the bug report and the shortlist - never the rest of the repository - are
sent to the model. A one-unit shortlist is selected without any model call; an
unusable reply degrades gracefully to the highest-ranked unit.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional

from ..llm.base import LLMBackend, LLMError
from ..models import FunctionUnit
from ..prompts import SELECT_SYSTEM, build_select_prompt, parse_select_reply
from ..tokens import TokenLedger


@dataclass
class RerankOutcome:
    unit: FunctionUnit
    reason: str
    llm_used: bool
    parsed_ok: bool
    raw: str = ""


class LLMReRanker:
    def __init__(self, backend: LLMBackend, cfg) -> None:
        self.backend = backend
        self.cfg = cfg

    def select(self, bug_report: str, shortlist: List[FunctionUnit], ledger: TokenLedger,
               on_token: Optional[Callable[[str], None]] = None) -> RerankOutcome:
        if len(shortlist) == 1:
            return RerankOutcome(shortlist[0], "Only one candidate - selected without calling the model.",
                                 llm_used=False, parsed_ok=True)
        prompt = build_select_prompt(bug_report, shortlist, self.cfg.rerank_truncate)
        try:
            comp = self.backend.complete(SELECT_SYSTEM, prompt, 120, on_token)
        except LLMError as exc:
            return RerankOutcome(shortlist[0], f"Model unavailable ({exc}); using the top-ranked candidate.",
                                 llm_used=False, parsed_ok=False)
        ledger.add("select", comp.tokens_in, comp.tokens_out)
        idx, reason = parse_select_reply(comp.text, len(shortlist))
        if idx is None:
            return RerankOutcome(shortlist[0],
                                 "Model reply could not be interpreted; fell back to the top-ranked candidate.",
                                 llm_used=True, parsed_ok=False, raw=comp.text)
        return RerankOutcome(shortlist[idx], reason or "(no reason given)", llm_used=True,
                             parsed_ok=True, raw=comp.text)
