"""MikuCompanion: the one object the API talks to. It wires everything together.

check-in numbers -> BurnoutPredictor (Random Forest + rules)
                 -> Ollama  : recommendations           (falls back to Gemini, then to templates)
                 -> Gemini  : thought + spoken line     (falls back to Ollama, then to templates)
                 -> Fish Audio : Miku's voice           (optional, text still returned if it fails)
"""
from __future__ import annotations

import base64
import logging
from dataclasses import asdict, dataclass, field
from typing import Optional

from .context import UserContext, UserContextRepository
from .llm.router import AllProvidersFailed, HybridLLM
from .ml.knowledge import ModelKnowledge
from .ml.predictor import BurnoutPredictor, CheckinData
from .persona import MikuPersona
from .outlook import Outlook, RiskForecaster
from .voice.fish import TTSProvider, VoiceError
from .warehouse import StarSchemaWarehouse

logger = logging.getLogger("aura.ai")


@dataclass
class CompanionResponse:
    prediction: dict
    recommendations: list
    thought: str
    say: str
    providers: dict
    degraded: bool
    audio_base64: Optional[str] = None
    audio_mime: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


class MikuCompanion:
    def __init__(self, predictor: BurnoutPredictor, persona: MikuPersona, llm: HybridLLM,
                 voice: Optional[TTSProvider], repository: UserContextRepository,
                 forecaster: Optional[RiskForecaster] = None, warehouse: Optional[StarSchemaWarehouse] = None):
        self.predictor = predictor
        self.persona = persona
        self.llm = llm
        self.voice = voice
        self.repository = repository
        self.forecaster = forecaster    # look-ahead risk (optional)
        self.warehouse = warehouse      # star schema analytics (optional)

    # ---------------------------------------------------------------- main flow
    def react(self, user_id: str, data: CheckinData, speak: bool = False) -> CompanionResponse:
        ctx = self.repository.get(user_id)
        pred = self.predictor.predict(data)
        facts = self.persona.facts(data, pred, ctx)
        providers, degraded = {}, False

        # 1) local AI: recommendations
        try:
            reply = self.llm.recommend(self.persona.insight_system(), self.persona.insight_prompt(facts),
                                       temperature=0.4, max_tokens=250)
            recs = self.persona.parse_recommendations(reply.text)
            providers["insight"] = reply.provider
            degraded |= reply.fallback_used
        except AllProvidersFailed:
            recs = self.persona.fallback_recommendations(pred, data)
            providers["insight"] = "template"
            degraded = True

        # 2) online AI: thinking + speaking
        try:
            reply = self.llm.speak(self.persona.speech_system(ctx), self.persona.speech_prompt(facts, recs),
                                   temperature=0.8, json_mode=True)
            thought, say = self.persona.parse_speech(reply.text)
            providers["speech"] = reply.provider
            degraded |= reply.fallback_used
        except AllProvidersFailed:
            thought, say = "", self.persona.fallback_line(pred, ctx)
            providers["speech"] = "template"
            degraded = True

        response = CompanionResponse(pred.to_dict(), recs, thought, say, providers, degraded)
        if speak:
            self._attach_voice(response)
        self._refresh_warehouse()
        return response

    def outlook(self, user_id: str) -> Outlook:
        """Look-ahead risk from habits + weather forecast. No LLM involved (cheap)."""
        if not self.forecaster:
            raise RuntimeError("outlook is not enabled")
        return self.forecaster.outlook(user_id)

    def comment_on_outlook(self, user_id: str, speak: bool = False) -> CompanionResponse:
        """Ollama suggests actions, Gemini turns them into Miku's warning, Fish Audio speaks it."""
        outlook = self.outlook(user_id).to_dict()
        if outlook["status"] != "ready":
            return CompanionResponse(outlook, [], "", outlook["message"], {"speech": "template"}, False)
        ctx = self.repository.get(user_id)
        facts = self.persona.outlook_facts(outlook, ctx)
        providers, degraded = {}, False
        try:
            reply = self.llm.recommend(self.persona.insight_system(), self.persona.outlook_insight_prompt(facts),
                                       temperature=0.4, max_tokens=250)
            recs = self.persona.parse_recommendations(reply.text)
            providers["insight"], degraded = reply.provider, degraded or reply.fallback_used
        except AllProvidersFailed:
            recs, _ = self.persona.outlook_fallback(outlook)
            providers["insight"], degraded = "template", True
        try:
            reply = self.llm.speak(self.persona.speech_system(ctx), self.persona.outlook_speech_prompt(facts, recs),
                                   temperature=0.8, json_mode=True)
            thought, say = self.persona.parse_speech(reply.text)
            providers["speech"], degraded = reply.provider, degraded or reply.fallback_used
        except AllProvidersFailed:
            thought, say = "", self.persona.outlook_fallback(outlook)[1]
            providers["speech"], degraded = "template", True
        response = CompanionResponse(outlook, recs, thought, say, providers, degraded)
        if speak:
            self._attach_voice(response)
        return response

    def weather_analysis(self, user_id: str) -> dict:
        if not self.warehouse or not self.warehouse.is_ready():
            return {"ready": False, "message": "Star schema is not installed yet. Run: python load_star.py"}
        self.warehouse.refresh()
        return self.warehouse.weather_analysis(user_id)

    def _refresh_warehouse(self) -> None:
        """Keep the star schema current after each check-in. Never breaks the reply."""
        try:
            if self.warehouse and self.warehouse.is_ready():
                self.warehouse.refresh()
        except Exception as e:
            logger.warning("warehouse refresh failed: %s", e)

    def ask(self, user_id: str, question: str, speak: bool = False) -> CompanionResponse:
        """Free question, for example 'which model are you using?'."""
        ctx = self.repository.get(user_id)
        providers, degraded = {}, False
        try:
            reply = self.llm.speak(self.persona.speech_system(ctx), self.persona.question_prompt(question, None),
                                   temperature=0.8, json_mode=True)
            thought, say = self.persona.parse_speech(reply.text)
            providers["speech"] = reply.provider
            degraded = reply.fallback_used
        except AllProvidersFailed:
            thought = ""
            say = "I cannot think properly right now. Both of my brains are offline. Try again in a moment."
            providers["speech"] = "template"
            degraded = True
        response = CompanionResponse({}, [], thought, say, providers, degraded)
        if speak:
            self._attach_voice(response)
        return response

    # ---------------------------------------------------------------- voice
    def synthesize(self, text: str) -> tuple:
        if not self.voice:
            raise VoiceError("voice is not enabled")
        return self.voice.synthesize(text), self.voice.mime

    def _attach_voice(self, response: CompanionResponse) -> None:
        try:
            audio, mime = self.synthesize(response.say)
            response.audio_base64 = base64.b64encode(audio).decode()
            response.audio_mime = mime
            response.providers["voice"] = "fish_audio"
        except VoiceError as e:
            logger.warning("voice failed: %s", e)
            response.providers["voice"] = "unavailable"
            response.degraded = True

    # ---------------------------------------------------------------- info
    def knowledge(self) -> ModelKnowledge:
        return self.persona.knowledge

    def status(self) -> dict:
        return {
            "llm": self.llm.status(),
            "voice": {"provider": "fish_audio", "configured": bool(self.voice and self.voice.is_configured())},
            "model_loaded": self.predictor.model_path.exists(),
        }
