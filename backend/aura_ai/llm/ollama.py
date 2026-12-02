"""Local AI. Used for insights and recommendations."""
from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

import httpx

from .base import LLMError, LLMProvider


class OllamaProvider(LLMProvider):
    name = "ollama"
    kind = "local"

    def __init__(self, host: str, model: str, timeout: float = 60.0):
        self.host = host.rstrip("/")
        hostname = urlsplit(self.host).hostname or ""
        try:
            is_loopback = ipaddress.ip_address(hostname).is_loopback
        except ValueError:
            is_loopback = hostname.lower().rstrip(".") == "localhost"
        self.is_local_endpoint = is_loopback
        self.model = model
        self.timeout = httpx.Timeout(timeout, connect=2.0)

    def generate(self, system, prompt, *, temperature=0.7, max_tokens=300, json_mode=False) -> str:
        body = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if json_mode:
            body["format"] = "json"
        try:
            r = httpx.post(f"{self.host}/api/chat", json=body, timeout=self.timeout)
            r.raise_for_status()
            text = (r.json().get("message") or {}).get("content", "").strip()
        except Exception as e:  # network, HTTP, JSON
            raise LLMError(f"ollama: {type(e).__name__}: {e}") from e
        if not text:
            raise LLMError("ollama: empty reply")
        return text

    def is_available(self) -> bool:
        """True when Ollama is running AND the configured model has been pulled."""
        try:
            r = httpx.get(f"{self.host}/api/tags", timeout=2)
            r.raise_for_status()
            names = [m.get("name", "") for m in r.json().get("models", [])]
            wanted = self.model if ":" in self.model else f"{self.model}:latest"
            return wanted in names
        except Exception:
            return False
