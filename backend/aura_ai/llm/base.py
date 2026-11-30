"""Common interface so Ollama, Gemini (or any future model) can be swapped freely."""
from __future__ import annotations

from abc import ABC, abstractmethod


class LLMError(RuntimeError):
    """A provider could not answer (offline, rate limit, bad key, empty reply)."""


class LLMProvider(ABC):
    name: str = "llm"
    kind: str = "local"  # "local" or "online"

    @abstractmethod
    def generate(self, system: str, prompt: str, *, temperature: float = 0.7,
                 max_tokens: int = 300, json_mode: bool = False) -> str:
        """Return the model text or raise LLMError."""

    @abstractmethod
    def is_available(self) -> bool:
        """Cheap health check used by /api/miku/status."""
