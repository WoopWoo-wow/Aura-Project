"""AURA AI layer: Miku (persona) + Ollama (local) + Gemini (online) + Fish Audio (voice).

Everything here is additive. Nothing in main.py, train_model.py or the SQL files is changed.
Start the API with:  uvicorn main_ai:app --reload
"""
from .config import AISettings
from .companion import MikuCompanion
from .factory import build_companion

__all__ = ["AISettings", "MikuCompanion", "build_companion"]
