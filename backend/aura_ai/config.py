"""One place for every setting. Values come from environment variables (.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _first_existing(candidates: Iterable[Path], default: Path) -> Path:
    for c in candidates:
        if c.exists():
            return c
    return default


@dataclass(frozen=True)
class AISettings:
    # ---- Selected provider for Miku's personalized analysis ----
    miku_provider: str = "gemini"

    # ---- Local AI (Ollama): optional local alternative ----
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:latest"
    ollama_timeout: float = 120.0

    # ---- Primary online AI provider ----
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-lite-latest"
    gemini_timeout: float = 45.0

    # ---- OpenAI: secondary online provider when Gemini is unavailable ----
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_timeout: float = 45.0

    # ---- Voice (Fish Audio): Miku's voice ----
    fish_api_key: str = ""
    fish_voice_id: str = ""          # the reference_id of the Miku voice model on Fish Audio
    fish_model: str = "s3-pro"       # value of the "model" header
    fish_format: str = "mp3"
    fish_timeout: float = 30.0

    # ---- Weather fallback timezone; coordinates are supplied per request ----
    weather_tz: str = "auto"
    weather_cache_seconds: int = 1800

    # ---- Security ----
    frontend_origins: tuple = ("http://localhost:5173", "http://127.0.0.1:5173")
    rate_limit_per_minute: int = 20   # Miku calls per user per minute

    # ---- Files ----
    model_path: Path = BACKEND_DIR / "burnout_model.pkl"
    comparison_path: Path = BACKEND_DIR / "model_comparison.txt"
    knowledge_path: Path = BACKEND_DIR / "miku_knowledge.json"

    @classmethod
    def from_env(cls) -> "AISettings":
        load_dotenv()
        env = os.getenv
        model_path = Path(env("BURNOUT_MODEL_PATH") or _first_existing(
            [BACKEND_DIR / "burnout_model.pkl", BACKEND_DIR.parent / "csv" / "burnout_model.pkl"],
            BACKEND_DIR / "burnout_model.pkl",
        ))
        comparison_path = Path(env("MODEL_COMPARISON_PATH") or _first_existing(
            [BACKEND_DIR / "model_comparison.txt", BACKEND_DIR.parent / "csv" / "model_comparison.txt"],
            BACKEND_DIR / "model_comparison.txt",
        ))
        miku_provider = env("MIKU_PROVIDER", cls.miku_provider).strip().lower()
        if miku_provider not in {"gemini", "ollama"}:
            raise ValueError("MIKU_PROVIDER must be 'gemini' or 'ollama'.")
        openai_api_key = env("OPENAI_API_KEY") or env("CHAT_GPT_KEY") or ""
        openai_model = env("OPENAI_MODEL") or env("CHAT_GPT_MODEL") or cls.openai_model
        return cls(
            miku_provider=miku_provider,
            ollama_host=env("OLLAMA_HOST", cls.ollama_host).rstrip("/"),
            ollama_model=env("OLLAMA_MODEL", cls.ollama_model),
            ollama_timeout=float(env("OLLAMA_TIMEOUT", cls.ollama_timeout)),
            gemini_api_key=env("GEMINI_API_KEY", ""),
            gemini_model=env("GEMINI_MODEL", cls.gemini_model),
            gemini_timeout=float(env("GEMINI_TIMEOUT", cls.gemini_timeout)),
            openai_api_key=openai_api_key,
            openai_model=openai_model,
            openai_timeout=float(env("OPENAI_TIMEOUT", cls.openai_timeout)),
            fish_api_key=env("FISH_API_KEY", ""),
            fish_voice_id=env("FISH_VOICE_ID", ""),
            fish_model=env("FISH_MODEL", cls.fish_model),
            fish_format=env("FISH_FORMAT", cls.fish_format),
            fish_timeout=float(env("FISH_TIMEOUT", cls.fish_timeout)),
            weather_tz=env("WEATHER_TZ", cls.weather_tz),
            weather_cache_seconds=int(env("WEATHER_CACHE_SECONDS", cls.weather_cache_seconds)),
            frontend_origins=tuple(o.strip().rstrip("/") for o in
                                   env("FRONTEND_ORIGINS", ",".join(cls.frontend_origins)).split(",") if o.strip()),
            rate_limit_per_minute=int(env("MIKU_RATE_LIMIT", cls.rate_limit_per_minute)),
            model_path=model_path,
            comparison_path=comparison_path,
            knowledge_path=Path(env("MIKU_KNOWLEDGE_PATH") or BACKEND_DIR / "miku_knowledge.json"),
        )
