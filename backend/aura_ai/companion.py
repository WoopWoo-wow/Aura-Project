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
    def react(self, user_id: str, data: CheckinData, speak: bool = False,
              weather_live: bool = True) -> CompanionResponse:
        ctx = self.repository.get(user_id)
        pred = self.predictor.predict(data)
        facts = self.persona.facts(data, pred, ctx, weather_live=weather_live)
        reply = self.llm.personal(
            self.persona.speech_system(ctx),
            self.persona.analysis_prompt(facts),
            temperature=0.2,
            json_mode=True,
            max_tokens=220,
        )
        thought, say, recs = self.persona.parse_analysis(reply.text)
        self.persona.validate_grounding(thought, say, recs, facts, ctx)
        response = CompanionResponse(
            pred.to_dict(), recs, thought, say,
            {"insight": reply.provider, "speech": reply.provider},
            reply.fallback_used,
        )
        if speak:
            self._attach_voice(response)
        return response

    def outlook(self, user_id: str, latitude: Optional[float] = None,
                longitude: Optional[float] = None, timezone_name: Optional[str] = None) -> Outlook:
        """Look-ahead risk from habits + weather forecast. No LLM involved (cheap)."""
        if not self.forecaster:
            raise RuntimeError("outlook is not enabled")
        return self.forecaster.outlook(user_id, latitude, longitude, timezone_name)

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
        reply = self.llm.personal(
            self.persona.speech_system(ctx),
            self.persona.analysis_prompt(facts),
            temperature=0.2,
            json_mode=True,
            max_tokens=220,
        )
        thought, say, recs = self.persona.parse_analysis(reply.text)
        self.persona.validate_grounding(thought, say, recs, facts, ctx)
        response = CompanionResponse(
            outlook, recs, thought, say,
            {"insight": reply.provider, "speech": reply.provider},
            reply.fallback_used,
        )
        if speak:
            self._attach_voice(response)
        return response

    def weather_analysis(self, user_id: str) -> dict:
        if not self.warehouse or not self.warehouse.is_ready():
            return {"ready": False, "message": "Star schema is not installed yet. Run: python load_star.py"}
        self.warehouse.refresh()
        return self.warehouse.weather_analysis(user_id)

    def ask(self, user_id: str, question: str, speak: bool = False) -> CompanionResponse:
        """Answer a question with the user's account history available as grounded context."""
        ctx = self.repository.get(user_id)
        reply = self.llm.personal(
            self.persona.speech_system(ctx),
            self.persona.question_prompt(question, ctx.history_summary()),
            temperature=0.2,
            json_mode=True,
            max_tokens=220,
        )
        thought, say = self.persona.parse_speech(reply.text)
        response = CompanionResponse({}, [], thought, say, {"speech": reply.provider}, reply.fallback_used)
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
