"""Chooses which AI answers, and falls back to the other one when it is down.

  recommend()  local first (Ollama), online (Gemini) as backup
  speak()      online first (Gemini), local (Ollama) as backup
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List

from .base import LLMError, LLMProvider

logger = logging.getLogger("aura.ai")


class AllProvidersFailed(LLMError):
    pass


@dataclass(frozen=True)
class LLMReply:
    text: str
    provider: str
    fallback_used: bool


class HybridLLM:
    def __init__(self, local: LLMProvider, online: LLMProvider):
        self.local = local
        self.online = online

    def recommend(self, system: str, prompt: str, **kw) -> LLMReply:
        return self._run([self.local, self.online], system, prompt, **kw)

    def speak(self, system: str, prompt: str, **kw) -> LLMReply:
        return self._run([self.online, self.local], system, prompt, **kw)

    def status(self) -> dict:
        return {
            self.local.name: {"kind": self.local.kind, "available": self.local.is_available()},
            self.online.name: {"kind": self.online.kind, "available": self.online.is_available()},
        }

    @staticmethod
    def _run(order: List[LLMProvider], system: str, prompt: str, **kw) -> LLMReply:
        errors = []
        for i, provider in enumerate(order):
            try:
                return LLMReply(provider.generate(system, prompt, **kw), provider.name, fallback_used=i > 0)
            except LLMError as e:
                logger.warning("provider %s failed: %s", provider.name, e)
                errors.append(str(e))
        raise AllProvidersFailed("; ".join(errors))
