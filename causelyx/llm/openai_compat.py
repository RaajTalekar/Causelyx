"""Optional Hosted LLM Backend (spec element 130).

Speaks the OpenAI-compatible ``/chat/completions`` protocol, so it also works
with LM Studio, llama.cpp server, vLLM, Groq, OpenRouter, etc. Source code is
sent to whatever server you point it at - the UI marks this backend as
"not local".
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Optional, Tuple

from .base import Completion, LLMBackend, LLMError, TokenCallback, estimate_tokens

DEFAULT_BASE = "https://api.openai.com/v1"


class OpenAICompatBackend(LLMBackend):
    name = "openai"
    local = False

    def __init__(self, cfg) -> None:
        super().__init__(cfg)
        host = cfg.host
        if not host or "11434" in host:         # Ollama default leaked through
            host = os.environ.get("OPENAI_BASE_URL", DEFAULT_BASE)
        self.base = host.rstrip("/")
        self.key = cfg.api_key or os.environ.get("OPENAI_API_KEY", "")
        # a LAN / loopback server (LM Studio, llama.cpp) keeps code on the machine
        self.local = any(h in self.base for h in ("localhost", "127.0.0.1", "0.0.0.0"))

    def _headers(self):
        h = {"Content-Type": "application/json"}
        if self.key:
            h["Authorization"] = f"Bearer {self.key}"
        return h

    def available(self) -> Tuple[bool, str]:
        if not self.key and not self.local:
            return False, "No API key. Set OPENAI_API_KEY or pass --api-key."
        try:
            req = urllib.request.Request(self.base + "/models", headers=self._headers())
            with urllib.request.urlopen(req, timeout=6):
                pass
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                return False, f"Server rejected the API key (HTTP {exc.code})."
            # many servers do not implement /models - treat other codes as reachable
        except (urllib.error.URLError, OSError):
            return False, f"Cannot reach {self.base}."
        return True, f"Hosted endpoint ready - {self.base} ({self.model})"

    def complete(self, system: str, prompt: str, max_tokens: int = 768,
                 on_token: Optional[TokenCallback] = None) -> Completion:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": prompt}],
            "temperature": self.cfg.temperature,
            "max_tokens": max_tokens,
        }
        req = urllib.request.Request(self.base + "/chat/completions",
                                     data=json.dumps(body).encode("utf-8"),
                                     headers=self._headers(), method="POST")
        started = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.request_timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise LLMError(f"Hosted API HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LLMError(f"Hosted API unreachable: {exc}") from exc
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected API response: {str(data)[:200]}") from exc
        if on_token:
            on_token(text)
        usage = data.get("usage") or {}
        return Completion(
            text,
            int(usage.get("prompt_tokens") or estimate_tokens(system + prompt)),
            int(usage.get("completion_tokens") or estimate_tokens(text)),
            self.model, time.time() - started)
