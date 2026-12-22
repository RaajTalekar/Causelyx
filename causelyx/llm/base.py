"""LLM Backend Interface (spec element 126).

Every other module depends only on this interface: one ``complete`` operation
that takes a system instruction, a user prompt and a maximum output length and
returns text plus input/output token counts, and an ``available`` check.
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

TokenCallback = Callable[[str], None]


class LLMError(RuntimeError):
    """Raised when a backend cannot produce a completion."""


@dataclass
class Completion:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    model: str = ""
    seconds: float = 0.0


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 characters per token) for repo-size metrics."""
    return int(math.ceil(len(text) / 4.0)) if text else 0


class LLMBackend(ABC):
    name = "base"
    is_llm = True          # False for the rule-based baseline
    local = True           # True when no source code leaves the machine

    def __init__(self, cfg) -> None:
        self.cfg = cfg

    @property
    def model(self) -> str:
        return self.cfg.model

    def label(self) -> str:
        return f"{self.name}:{self.model}"

    @abstractmethod
    def available(self) -> Tuple[bool, str]:
        """Return (ok, message). Must not touch the repository."""

    @abstractmethod
    def complete(self, system: str, prompt: str, max_tokens: int = 768,
                 on_token: Optional[TokenCallback] = None) -> Completion:
        """Run one completion. ``on_token`` receives streamed text pieces."""
