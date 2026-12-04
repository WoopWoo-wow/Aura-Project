"""AURA AI layer: Miku, Gemini or local Ollama, and optional Fish Audio voice.

Start the combined API with:  uvicorn main_ai:app --reload
"""
from .config import AISettings
from .companion import MikuCompanion
from .factory import build_companion

__all__ = ["AISettings", "MikuCompanion", "build_companion"]
