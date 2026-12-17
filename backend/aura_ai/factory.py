"""Builds a ready MikuCompanion from settings (the only place that knows every concrete class)."""
from __future__ import annotations

import os
from typing import Optional

from .companion import MikuCompanion
from .config import AISettings
from .context import UserContextRepository
from .llm.gemini import GeminiProvider
from .llm.openai import OpenAIProvider
from .llm.ollama import OllamaProvider
from .llm.router import HybridLLM
from .ml.knowledge import PersonaKnowledgeBuilder
from .ml.predictor import BurnoutPredictor
from .outlook import HabitRepository, RiskForecaster
from .persona import MikuPersona
from .voice.fish import FishAudioVoice
from .warehouse import StarSchemaWarehouse
from .weather import OpenMeteoClient


def make_knowledge_builder(settings: AISettings) -> PersonaKnowledgeBuilder:
    predictor = BurnoutPredictor(settings.model_path)
    return PersonaKnowledgeBuilder(predictor, settings.comparison_path, settings.knowledge_path)


def build_companion(settings: Optional[AISettings] = None, database_url: Optional[str] = None) -> MikuCompanion:
    s = settings or AISettings.from_env()
    predictor = BurnoutPredictor(s.model_path)
    knowledge = PersonaKnowledgeBuilder(predictor, s.comparison_path, s.knowledge_path).load_or_build()
    llm = HybridLLM(
        local=OllamaProvider(s.ollama_host, s.ollama_model, s.ollama_timeout),
        online=GeminiProvider(s.gemini_api_key, s.gemini_model, s.gemini_timeout),
        personal_provider=s.miku_provider,
        fallback_online=OpenAIProvider(s.openai_api_key, s.openai_model, s.openai_timeout),
    )
    voice = FishAudioVoice(s.fish_api_key, s.fish_voice_id, s.fish_model, s.fish_format, s.fish_timeout)
    db_url = database_url or os.environ.get("DATABASE_URL", "")
    repo = UserContextRepository(db_url)
    weather = OpenMeteoClient(timezone_name=s.weather_tz, cache_seconds=s.weather_cache_seconds)
    forecaster = RiskForecaster(predictor, weather, HabitRepository(db_url))
    return MikuCompanion(predictor, MikuPersona(knowledge), llm, voice, repo,
                         forecaster=forecaster, warehouse=StarSchemaWarehouse(db_url))
