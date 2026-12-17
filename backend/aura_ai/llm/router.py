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
    def __init__(
        self,
        local: LLMProvider,
        online: LLMProvider,
        personal_provider: str = "ollama",
        fallback_online: LLMProvider | None = None,
    ):
        if personal_provider not in {"gemini", "ollama"}:
            raise ValueError("personal_provider must be 'gemini' or 'ollama'.")
        self.local = local
        self.online = online
        self.fallback_online = fallback_online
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
        """Prefer Gemini, then OpenAI, then loopback Ollama in Gemini mode."""
        if self.personal_provider == "ollama":
            return self.local_only(system, prompt, **kw)

        providers = [self.online]
        if self.fallback_online is not None:
            providers.append(self.fallback_online)
        errors = []
        for index, provider in enumerate(providers):
            try:
                return LLMReply(
                    provider.generate(system, prompt, **kw),
                    provider.name,
                    fallback_used=index > 0,
                )
            except LLMError as error:
                logger.warning("personal provider %s failed: %s", provider.name, error)
                errors.append(str(error))

        if not getattr(self.local, "is_local_endpoint", True):
            logger.warning("skipping non-loopback local fallback for personal analysis")
            raise AllProvidersFailed("; ".join(errors))

        if not self.local.is_available():
            raise AllProvidersFailed("; ".join(errors))
        try:
            return LLMReply(self.local.generate(system, prompt, **kw), self.local.name, True)
        except LLMError as local_error:
            logger.warning("local fallback provider %s failed: %s", self.local.name, local_error)
            errors.append(str(local_error))
            raise AllProvidersFailed("; ".join(errors)) from local_error

    def status(self) -> dict:
        status = {
            self.local.name: {"kind": self.local.kind, "available": self.local.is_available()},
            self.online.name: {"kind": self.online.kind, "available": self.online.is_available()},
            "personal_analysis_provider": self.personal_provider,
        }
        if self.fallback_online is not None:
            status[self.fallback_online.name] = {
                "kind": self.fallback_online.kind,
                "available": self.fallback_online.is_available(),
            }
            status["personal_analysis_fallbacks"] = [self.fallback_online.name]
            if getattr(self.local, "is_local_endpoint", True):
                status["personal_analysis_fallbacks"].append(self.local.name)
        return status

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
