"""Local LLM Backend (spec element 128) - talks to an Ollama server.

Runs entirely on loopback: no account, key or subscription, and no source code
leaves the computer. Uses only the standard library (urllib).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import List, Optional, Tuple

from .base import Completion, LLMBackend, LLMError, TokenCallback, estimate_tokens


def _norm(name: str) -> str:
    return name if ":" in name else name + ":latest"


class OllamaBackend(LLMBackend):
    name = "ollama"
    local = True

    def __init__(self, cfg) -> None:
        super().__init__(cfg)
        self.host = (cfg.host or "http://localhost:11434").rstrip("/")

    # -- availability -----------------------------------------------------------
    def installed_models(self) -> List[str]:
        req = urllib.request.Request(self.host + "/api/tags")
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [m.get("name", "") for m in data.get("models", [])]

    def available(self) -> Tuple[bool, str]:
        try:
            models = self.installed_models()
        except (urllib.error.URLError, OSError, ValueError):
            return False, (f"Cannot reach Ollama at {self.host}. "
                           "Start it with `ollama serve` (or open the Ollama app).")
        wanted = _norm(self.model)
        if wanted not in [_norm(m) for m in models]:
            have = ", ".join(models) if models else "none"
            return False, (f"Model '{self.model}' is not installed (installed: {have}). "
                           f"Run: ollama pull {self.model}")
        return True, f"Ollama ready - model {self.model}"

    # -- completion ---------------------------------------------------------------
    def complete(self, system: str, prompt: str, max_tokens: int = 768,
                 on_token: Optional[TokenCallback] = None) -> Completion:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "stream": True,
            "options": {
                "temperature": self.cfg.temperature,
                "num_predict": max_tokens,
                "num_ctx": 4096,
            },
        }
        req = urllib.request.Request(
            self.host + "/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        started = time.time()
        parts: List[str] = []
        tokens_in = tokens_out = 0
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.request_timeout) as resp:
                for raw in resp:
                    raw = raw.strip()
                    if not raw:
                        continue
                    msg = json.loads(raw.decode("utf-8"))
                    if "error" in msg:
                        raise LLMError(f"Ollama error: {msg['error']}")
                    piece = (msg.get("message") or {}).get("content", "")
                    if piece:
                        parts.append(piece)
                        if on_token:
                            on_token(piece)
                    if msg.get("done"):
                        tokens_in = int(msg.get("prompt_eval_count") or 0)
                        tokens_out = int(msg.get("eval_count") or 0)
                        break
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise LLMError(f"Ollama HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError(f"Lost connection to Ollama at {self.host}: {exc}") from exc
        text = "".join(parts)
        if not tokens_in:
            tokens_in = estimate_tokens(system + prompt)
        if not tokens_out:
            tokens_out = estimate_tokens(text)
        return Completion(text, tokens_in, tokens_out, self.model, time.time() - started)
