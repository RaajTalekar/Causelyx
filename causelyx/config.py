"""Run configuration.

Defaults follow the specification (shortlist K=8, call expansion N=3 / +4,
fallback limit 12, re-rank truncation 600 chars). The three ``*_signal`` /
``evidence`` switches are Phase-II extensions that can be turned off to
reproduce the paper-exact Phase-I behaviour (used by the ablation study).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Dict, List

DEFAULT_MODEL = "qwen2.5-coder:7b"
DEFAULT_HOST = "http://localhost:11434"


@dataclass
class Config:
    # --- backend -----------------------------------------------------------
    backend: str = "ollama"            # ollama | openai | baseline
    model: str = DEFAULT_MODEL
    host: str = DEFAULT_HOST
    api_key: str = ""                  # only for hosted backends
    temperature: float = 0.1
    max_output_tokens: int = 768
    request_timeout: float = 300.0

    # --- localization (spec section 5/6) ---------------------------------------
    top_k: int = 8                     # K: keyword-scored shortlist size
    callee_top_n: int = 3              # N: expand callees of the top N units
    callee_limit: int = 4              # extra units appended on top of K
    fallback_limit: int = 12           # small-repo fallback threshold
    rerank_truncate: int = 600         # chars of each unit shown to re-ranker
    use_callee_expansion: bool = True  # ablation switch (Phase-I v2 feature)
    use_test_signal: bool = True       # Phase-II: failing-test evidence

    # --- repair (spec section 7/8) ---------------------------------------------
    max_attempts: int = 3
    switch_unit_after: int = 2         # failures on one unit before trying the next
    feedback_on_retry: bool = True     # embodiment (iii): show failing output on retry
    evidence_first_attempt: bool = False   # show failing-test output on attempt 1 too
    class_context: bool = False        # show related class code (attribute definitions) for methods

    # --- verification (spec section 4) -----------------------------------------
    test_timeout: float = 120.0
    runner: str = "auto"               # auto | pytest | builtin
    python: str = ""                   # interpreter for the target repo ("" = ours)
    strict_acceptance: bool = True     # every test must pass (spec default)
    acceptance: str = "strict"         # strict | regression (for real repos with unrelated failures)
    known_failing: List[str] = field(default_factory=list)   # tests that fail with and without the fix
    test_targets: List[str] = field(default_factory=list)    # restrict the run to these files/ids

    # --- output ----------------------------------------------------------------
    explain: bool = True               # Phase-II: root-cause analysis
    price_in: float = 0.0              # $ per 1M input tokens  (0 for local)
    price_out: float = 0.0             # $ per 1M output tokens (0 for local)

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["api_key"] = "***" if self.api_key else ""
        return d

    @classmethod
    def from_dict(cls, data: Dict) -> "Config":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in (data or {}).items() if k in known and v is not None})
