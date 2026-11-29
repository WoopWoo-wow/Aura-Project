"""Hardening that is applied from main_ai.py, so main.py itself is never edited.

- CORS: main.py allows every website ("*"). harden_app() swaps it for your frontend's address only.
- JWT secret: warns at startup when the secret is short or still a placeholder.
- RateLimiter: protects your free Gemini quota and Fish Audio credits from spam.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque
from typing import Iterable

from fastapi import FastAPI, HTTPException
from starlette.middleware.cors import CORSMiddleware

logger = logging.getLogger("aura.ai")
WEAK_SECRETS = {"", "secret", "changeme", "change-me", "your_secret", "your-secret", "test", "jwt_secret"}


def harden_app(app: FastAPI, allowed_origins: Iterable[str]) -> None:
    origins = [o for o in allowed_origins if o]
    app.user_middleware = [m for m in app.user_middleware if m.cls is not CORSMiddleware]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.middleware_stack = None  # rebuild with the new rules
    logger.info("CORS limited to %s", origins)


def check_jwt_secret(secret: str) -> list:
    problems = []
    if secret.strip().lower() in WEAK_SECRETS:
        problems.append("JWT_SECRET looks like a placeholder")
    if len(secret) < 32:
        problems.append(f"JWT_SECRET is only {len(secret)} characters (use 32+)")
    for p in problems:
        logger.warning("SECURITY: %s. Make one with: python -c \"import secrets; print(secrets.token_urlsafe(48))\"", p)
    return problems


class RateLimiter:
    """At most `max_calls` per `per_seconds` for each key (the user id). In memory, per server process."""

    def __init__(self, max_calls: int = 20, per_seconds: int = 60):
        self.max_calls, self.per_seconds = max_calls, per_seconds
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.per_seconds:
                q.popleft()
            if len(q) >= self.max_calls:
                retry = int(self.per_seconds - (now - q[0])) + 1
                raise HTTPException(429, f"Slow down, Miku needs a break. Try again in {retry}s.",
                                    headers={"Retry-After": str(retry)})
            q.append(now)
