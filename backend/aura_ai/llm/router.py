"""Routes Miku's personal analysis to the explicitly selected provider."""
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
    def __init__(self, local: LLMProvider, online: LLMProvider, personal_provider: str = "ollama"):
        if personal_provider not in {"gemini", "ollama"}:
            raise ValueError("personal_provider must be 'gemini' or 'ollama'.")
        self.local = local
        self.online = online
        self.personal_provider = personal_provider

    def recommend(self, system: str, prompt: str, **kw) -> LLMReply:
        return self._run([self.local, self.online], system, prompt, **kw)

    def speak(self, system: str, prompt: str, **kw) -> LLMReply:
        return self._run([self.online, self.local], system, prompt, **kw)

    def local_only(self, system: str, prompt: str, **kw) -> LLMReply:
        """Analyze personal user data without sending it to the online provider."""
        if not getattr(self.local, "is_local_endpoint", True):
            raise AllProvidersFailed("personal analysis requires a loopback Ollama endpoint")
        try:
            return LLMReply(self.local.generate(system, prompt, **kw), self.local.name, False)
        except LLMError as e:
            logger.warning("local provider %s failed: %s", self.local.name, e)
            raise AllProvidersFailed(str(e)) from e

    def personal(self, system: str, prompt: str, **kw) -> LLMReply:
        """Prefer the configured provider, with only a local fallback for Gemini mode."""
        if self.personal_provider == "ollama":
            return self.local_only(system, prompt, **kw)

        if not getattr(self.local, "is_local_endpoint", True):
            logger.warning("skipping non-loopback local fallback for personal analysis")
            return self._personal_online(system, prompt, **kw)

        try:
            return LLMReply(self.online.generate(system, prompt, **kw), self.online.name, False)
        except LLMError as e:
            logger.warning("selected personal provider %s failed: %s", self.online.name, e)
            if not self.local.is_available():
                raise AllProvidersFailed(str(e)) from e
            try:
                return LLMReply(self.local.generate(system, prompt, **kw), self.local.name, True)
            except LLMError as local_error:
                logger.warning("local fallback provider %s failed: %s", self.local.name, local_error)
                raise AllProvidersFailed(f"{e}; {local_error}") from local_error

    def _personal_online(self, system: str, prompt: str, **kw) -> LLMReply:
        try:
            return LLMReply(self.online.generate(system, prompt, **kw), self.online.name, False)
        except LLMError as e:
            logger.warning("selected personal provider %s failed: %s", self.online.name, e)
            raise AllProvidersFailed(str(e)) from e

    def status(self) -> dict:
        return {
            self.local.name: {"kind": self.local.kind, "available": self.local.is_available()},
            self.online.name: {"kind": self.online.kind, "available": self.online.is_available()},
            "personal_analysis_provider": self.personal_provider,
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
