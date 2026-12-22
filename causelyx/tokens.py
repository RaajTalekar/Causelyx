"""Token Accounting Module (spec element 132)."""
from __future__ import annotations

from typing import Dict


class TokenLedger:
    """Accumulates tokens per stage (select / repair / explain)."""

    def __init__(self) -> None:
        self.stages: Dict[str, Dict[str, int]] = {}

    def add(self, stage: str, tokens_in: int, tokens_out: int) -> None:
        s = self.stages.setdefault(stage, {"in": 0, "out": 0, "calls": 0})
        s["in"] += int(tokens_in)
        s["out"] += int(tokens_out)
        s["calls"] += 1

    @property
    def total_in(self) -> int:
        return sum(s["in"] for s in self.stages.values())

    @property
    def total_out(self) -> int:
        return sum(s["out"] for s in self.stages.values())

    @property
    def total(self) -> int:
        return self.total_in + self.total_out

    def cost(self, price_in_per_m: float = 0.0, price_out_per_m: float = 0.0) -> float:
        """Dollar cost; zero for the local backend."""
        return (self.total_in * price_in_per_m + self.total_out * price_out_per_m) / 1e6

    def per_verified_fix(self, verified: int) -> float:
        return self.total / verified if verified else float("nan")

    def to_dict(self) -> Dict[str, Dict[str, int]]:
        return {k: dict(v) for k, v in self.stages.items()}
