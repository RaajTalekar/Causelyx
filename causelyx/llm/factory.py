"""Backend factory - a different model is a change of configuration only."""
from __future__ import annotations

from .base import LLMBackend
from .baseline import BaselineBackend
from .ollama import OllamaBackend
from .openai_compat import OpenAICompatBackend

BACKENDS = {
    "ollama": OllamaBackend,
    "openai": OpenAICompatBackend,
    "baseline": BaselineBackend,
}


def make_backend(cfg) -> LLMBackend:
    name = (cfg.backend or "ollama").lower()
    if name not in BACKENDS:
        raise ValueError(f"unknown backend '{name}' (choose: {', '.join(BACKENDS)})")
    return BACKENDS[name](cfg)
