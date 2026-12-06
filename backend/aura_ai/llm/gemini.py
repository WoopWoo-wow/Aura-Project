"""Google Gemini provider for the explicitly selected online AI mode."""
from __future__ import annotations

import time

import httpx

from .base import LLMError, LLMProvider

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_ATTEMPTS = 3
RETRYABLE_STATUSES = {500, 502, 503, 504}


class GeminiProvider(LLMProvider):
    name = "gemini"
    kind = "online"

    def __init__(self, api_key: str, model: str, timeout: float = 30.0):
        self.api_key = api_key
        self.model = model
        self.timeout = httpx.Timeout(timeout, connect=4.0)

    def _headers(self) -> dict:
        return {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}

    def generate(self, system, prompt, *, temperature=0.7, max_tokens=1024, json_mode=False) -> str:
        if not self.api_key:
            raise LLMError("gemini: GEMINI_API_KEY is not set")
        config = {"temperature": temperature, "maxOutputTokens": max_tokens}
        if json_mode:
            config["responseMimeType"] = "application/json"
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": config,
        }
        try:
            for attempt in range(MAX_ATTEMPTS):
                try:
                    r = self._post(self.model, body)
                except httpx.TransportError as e:
                    if attempt == MAX_ATTEMPTS - 1:
                        raise LLMError(f"gemini: {type(e).__name__}: {e}") from e
                    time.sleep(0.5 * (2 ** attempt))
                    continue

                if r.status_code == 429:
                    raise LLMError("gemini: free-tier rate limit reached")
                if r.status_code in RETRYABLE_STATUSES:
                    if attempt < MAX_ATTEMPTS - 1:
                        time.sleep(0.5 * (2 ** attempt))
                        continue
                    raise LLMError(
                        f"gemini: temporary server failure (HTTP {r.status_code}) "
                        f"after {MAX_ATTEMPTS} attempts"
                    )

                r.raise_for_status()
                parts = r.json()["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts).strip()
                break
        except LLMError:
            raise
        except Exception as e:
            raise LLMError(f"gemini: {type(e).__name__}: {e}") from e
        if not text:
            raise LLMError("gemini: empty reply (possibly blocked by safety filter)")
        return text

    def _post(self, model: str, body: dict) -> httpx.Response:
        return httpx.post(f"{API_ROOT}/{model}:generateContent",
                          headers=self._headers(), json=body, timeout=self.timeout)

    def is_available(self) -> bool:
        if not self.api_key:
            return False
        try:
            r = httpx.get(f"{API_ROOT}/{self.model}", headers=self._headers(), timeout=4)
            return r.status_code == 200
        except Exception:
            return False
