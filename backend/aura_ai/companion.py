"""MikuCompanion: the application service connecting user data, AI, prediction, and voice."""
from __future__ import annotations

import base64
import logging
from dataclasses import asdict, dataclass, field
from typing import Optional

from .context import UserContext, UserContextRepository
from .llm.router import HybridLLM
from .ml.knowledge import ModelKnowledge
from .ml.predictor import BurnoutPredictor, CheckinData
from .persona import MikuPersona
from .outlook import Outlook, RiskForecaster
from .voice.fish import TTSProvider, VoiceDelivery, VoiceError
from .weather import WeatherUnavailable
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
    def react(self, user_id: str, data: CheckinData, speak: bool = False,
              weather_live: bool = True, timezone_name: Optional[str] = None) -> CompanionResponse:
        ctx = self.repository.get(user_id)
        pred = self.predictor.predict(data)
        facts = self.persona.facts(
            data, pred, ctx, weather_live=weather_live, timezone_name=timezone_name
        )
        system = self.persona.speech_system(ctx)
        prompt = self.persona.analysis_prompt(facts)
        last_error = None
        for _attempt in range(3):
            reply = self.llm.personal(
                system,
                prompt,
                temperature=0.2,
                json_mode=True,
                max_tokens=360,
            )
            try:
                thought, say, recs = self.persona.parse_analysis(reply.text)
                self.persona.validate_grounding(thought, say, recs, facts, ctx)
                break
            except ValueError as error:
                last_error = error
        else:
            raise last_error
        response = CompanionResponse(
            pred.to_dict(), recs, thought, say,
            {"insight": reply.provider, "speech": reply.provider},
            reply.fallback_used,
        )
        if speak:
            self._attach_voice(response, self._voice_delivery(pred.label))
        return response

    def outlook(self, user_id: str, latitude: Optional[float] = None,
                longitude: Optional[float] = None, timezone_name: Optional[str] = None) -> Outlook:
        """Look-ahead risk from habits + weather forecast. No LLM involved (cheap)."""
        if not self.forecaster:
            raise RuntimeError("outlook is not enabled")
        return self.forecaster.outlook(user_id, latitude, longitude, timezone_name)

    def search_weather_locations(self, query: str) -> list:
        if not self.forecaster:
            raise WeatherUnavailable("Weather is not enabled.")
        return self.forecaster.weather.search_locations(query)

    def current_weather(self, latitude: float, longitude: float, timezone_name: str = "auto") -> dict:
        if not self.forecaster:
            raise WeatherUnavailable("Weather is not enabled.")
        return self.forecaster.weather.current(latitude, longitude, timezone_name)

    def comment_on_outlook(self, user_id: str, speak: bool = False,
                           latitude: Optional[float] = None, longitude: Optional[float] = None,
                           timezone_name: Optional[str] = None) -> CompanionResponse:
        """Have Miku interpret the forecast and history in one AI request."""
        outlook = self.outlook(user_id, latitude, longitude, timezone_name).to_dict()
        ctx = self.repository.get(user_id)
        facts = (
            self.persona.outlook_facts(outlook, ctx)
            if outlook["status"] == "ready"
            else f"Forecast status: {outlook.get('message', 'unavailable')}\n{ctx.history_summary()}"
        )
        facts = self.persona.add_local_time(facts, timezone_name)
        reply = self.llm.personal(
            self.persona.speech_system(ctx),
            self.persona.analysis_prompt(facts),
            temperature=0.2,
            json_mode=True,
            max_tokens=360,
        )
        thought, say, recs = self.persona.parse_analysis(reply.text)
        self.persona.validate_grounding(thought, say, recs, facts, ctx)
        response = CompanionResponse(
            outlook, recs, thought, say,
            {"insight": reply.provider, "speech": reply.provider},
            reply.fallback_used,
        )
        if speak:
            self._attach_voice(response, self._voice_delivery(outlook.get("peak_label")))
        return response

    def weather_analysis(self, user_id: str) -> dict:
        if not self.warehouse or not self.warehouse.is_ready():
            return {"ready": False, "message": "Star schema is not installed yet. Run: python load_star.py"}
        self.warehouse.refresh()
        return self.warehouse.weather_analysis(user_id)

    def ask(self, user_id: str, question: str, speak: bool = False,
            timezone_name: Optional[str] = None) -> CompanionResponse:
        """Answer a question with the user's account history available as grounded context."""
        ctx = self.repository.get(user_id)
        history_facts = ctx.history_summary() if ctx.recent_logs or ctx.history_stats.get("count") else None
        reply = self.llm.personal(
            self.persona.speech_system(ctx, conversational=True),
            self.persona.question_prompt(question, history_facts, timezone_name=timezone_name),
            temperature=0.8,
            json_mode=True,
        )
        thought, say = self.persona.parse_speech(reply.text)
        provider = reply.provider
        degraded = reply.fallback_used
        response = CompanionResponse({}, [], thought, say, {"speech": provider}, degraded)
        if speak:
            self._attach_voice(response)
        return response

    # ---------------------------------------------------------------- voice
    def synthesize(self, text: str, delivery: VoiceDelivery = "playful") -> tuple:
        if not self.voice:
            raise VoiceError("voice is not enabled")
        return self.voice.synthesize(text, delivery), self.voice.mime

    @staticmethod
    def _voice_delivery(risk_label: Optional[str]) -> VoiceDelivery:
        if risk_label and risk_label.lower() == "high":
            return "worried"
        if risk_label and risk_label.lower() == "moderate":
            return "concerned"
        return "playful"

    def _attach_voice(
        self, response: CompanionResponse, delivery: VoiceDelivery = "playful"
    ) -> None:
        try:
            audio, mime = self.synthesize(response.say, delivery)
            response.audio_base64 = base64.b64encode(audio).decode()
            response.audio_mime = mime
            response.providers["voice"] = "fish_audio"
        except VoiceError as e:
            logger.warning("voice failed: %s", e)
            response.providers["voice"] = "unavailable"

    # ---------------------------------------------------------------- info
    def knowledge(self) -> ModelKnowledge:
        return self.persona.knowledge

    def status(self) -> dict:
        return {
            "llm": self.llm.status(),
            "voice": {"provider": "fish_audio", "configured": bool(self.voice and self.voice.is_configured())},
            "model_loaded": self.predictor.model_path.exists(),
        }
