"""Online AI (Gemini free tier). Used for thinking and for Miku's spoken lines."""
from __future__ import annotations

import httpx

from .base import LLMError, LLMProvider

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"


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
        config = {"temperature": temperature, "maxOutputTokens": max(max_tokens, 512)}
        if json_mode:
            config["responseMimeType"] = "application/json"
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": config,
        }
        try:
            r = self._post(self.model, body)
            if r.status_code == 404:
                # The model name may be retired or unavailable for this key: find one that works.
                for alt in self._discover():
                    r = self._post(alt, body)
                    if r.status_code != 404:
                        self.model = alt  # remember the working one
                        break
            if r.status_code == 429:
                raise LLMError("gemini: free-tier rate limit reached")
            r.raise_for_status()
            parts = r.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts).strip()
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

    def _discover(self) -> list:
        """Asks Google which models this key can use; prefers flash, then flash-lite, then anything text."""
        try:
            r = httpx.get(API_ROOT, headers=self._headers(), params={"pageSize": 200}, timeout=8)
            r.raise_for_status()
            names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
                     if "generateContent" in m.get("supportedGenerationMethods", [])]
        except Exception:
            return []
        usable = [n for n in names if n.startswith("gemini") and not any(
            x in n for x in ("image", "tts", "embedding", "live", "audio", "preview-", "robotics", "computer"))]
        usable.sort(key=lambda n: (("flash" not in n) + ("lite" in n), "latest" not in n, n))
        return [n for n in usable if n != self.model][:4]

    def is_available(self) -> bool:
        if not self.api_key:
            return False
        try:
            r = httpx.get(f"{API_ROOT}/{self.model}", headers=self._headers(), timeout=4)
            return r.status_code == 200
        except Exception:
            return False
