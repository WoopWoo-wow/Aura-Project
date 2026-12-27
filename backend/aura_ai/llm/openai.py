"""OpenAI Chat Completions provider used as Miku's online fallback."""
from __future__ import annotations

import time

import httpx

from .base import LLMError, LLMProvider

API_ROOT = "https://api.openai.com/v1"
MAX_ATTEMPTS = 3
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


class OpenAIProvider(LLMProvider):
    name = "openai"
    kind = "online"

    def __init__(self, api_key: str, model: str = "gpt-4o-mini", timeout: float = 45.0):
        self.api_key = api_key
        self.model = model
        self.timeout = httpx.Timeout(timeout, connect=min(4.0, timeout))

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def generate(self, system, prompt, *, temperature=0.7, max_tokens=1024, json_mode=False) -> str:
        if not self.api_key:
            raise LLMError("openai: OPENAI_API_KEY is not set")
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = httpx.post(
                    f"{API_ROOT}/chat/completions",
                    headers=self._headers(),
                    json=body,
                    timeout=self.timeout,
                )
            except httpx.TransportError as exc:
                if attempt == MAX_ATTEMPTS - 1:
                    raise LLMError(f"openai: {type(exc).__name__}: {exc}") from exc
                time.sleep(0.5 * (2 ** attempt))
                continue
            except Exception as exc:
                raise LLMError(f"openai: {type(exc).__name__}: {exc}") from exc

            status_code = getattr(response, "status_code", 200)
            if status_code in RETRYABLE_STATUSES:
                if attempt < MAX_ATTEMPTS - 1:
                    retry_after = getattr(response, "headers", {}).get("Retry-After")
                    try:
                        delay = float(retry_after) if retry_after else 0.5 * (2 ** attempt)
                    except (TypeError, ValueError):
                        delay = 0.5 * (2 ** attempt)
                    time.sleep(min(delay, 8.0))
                    continue
                raise LLMError(f"openai: request failed (HTTP {status_code})")

            try:
                response.raise_for_status()
                text = response.json()["choices"][0]["message"]["content"].strip()
            except httpx.HTTPStatusError as exc:
                raise LLMError(f"openai: request failed (HTTP {exc.response.status_code})") from exc
            except Exception as exc:
                raise LLMError(f"openai: {type(exc).__name__}: {exc}") from exc
            break
        if not text:
            raise LLMError("openai: empty reply")
        return text

    def is_available(self) -> bool:
        if not self.api_key:
            return False
        try:
            response = httpx.get(
                f"{API_ROOT}/models/{self.model}",
                headers=self._headers(),
                timeout=4.0,
            )
            return response.status_code == 200
        except Exception:
            return False
