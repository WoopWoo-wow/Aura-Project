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
        try:
            reply = self.llm.personal(
                self.persona.speech_system(ctx),
                self.persona.analysis_prompt(facts),
                temperature=0.2,
                json_mode=True,
                max_tokens=360,
            )
            thought, say, recs = self.persona.parse_analysis(reply.text)
            provider = reply.provider
            degraded = reply.fallback_used
        except ValueError:
            logger.warning("using grounded Miku fallback after an invalid AI analysis")
            thought = "Today's check-in is the clearest signal; the longer history is not enough to establish a trend."
            say = self._grounded_reaction(data, pred, ctx)
            recs = self._grounded_recommendations(data)
            provider = "grounded_fallback"
            degraded = True
        try:
            self.persona.validate_grounding(thought, say, recs, facts, ctx)
        except ValueError:
            logger.warning("replacing ungrounded Miku check-in response with the grounded fallback")
            thought = "Today's check-in is the clearest signal; the longer history is not enough to establish a trend."
            say = self._grounded_reaction(data, pred, ctx)
            recs = self._grounded_recommendations(data)
            provider = "grounded_fallback"
            degraded = True
        response = CompanionResponse(
            pred.to_dict(), recs, thought, say,
            {"insight": provider, "speech": provider},
            degraded,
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
        try:
            reply = self.llm.personal(
                self.persona.speech_system(ctx),
                self.persona.analysis_prompt(facts),
                temperature=0.2,
                json_mode=True,
                max_tokens=360,
            )
            thought, say, recs = self.persona.parse_analysis(reply.text)
            provider = reply.provider
            degraded = reply.fallback_used
        except ValueError:
            logger.warning("using grounded Miku fallback after an invalid outlook analysis")
            thought = "The outlook combines recent habits with the available forecast, without claiming certainty."
            say = (
                "Here is the useful part of the outlook: it is a planning signal, not a prediction of what will definitely happen. "
                "I would use it to choose the easiest adjustment for the next few days instead of trying to control every variable. "
                "A steadier sleep routine, a calmer start to study blocks, and fewer late distractions can make a difference "
                "without demanding perfection. Keep the next step small, and let the pattern become clearer over more check-ins."
            )
            recs = [
                "Keep the next study and sleep transition simple and realistic.",
                "Reduce one avoidable distraction during the evening.",
            ]
            provider = "grounded_fallback"
            degraded = True
        try:
            self.persona.validate_grounding(thought, say, recs, facts, ctx)
        except ValueError:
            logger.warning("replacing ungrounded Miku outlook response with the grounded fallback")
            thought = "The outlook combines recent habits with the available forecast, without claiming certainty."
            say = (
                "Here is the useful part of the outlook: it is a planning signal, not a prediction of what will definitely happen. "
                "I would use it to choose the easiest adjustment for the next few days instead of trying to control every variable. "
                "A steadier sleep routine, a calmer start to study blocks, and fewer late distractions can make a difference "
                "without demanding perfection. Keep the next step small, and let the pattern become clearer over more check-ins."
            )
            recs = [
                "Keep the next study and sleep transition simple and realistic.",
                "Reduce one avoidable distraction during the evening.",
            ]
            provider = "grounded_fallback"
            degraded = True
        response = CompanionResponse(
            outlook, recs, thought, say,
            {"insight": provider, "speech": provider},
            degraded,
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
            self.persona.speech_system(ctx, conversational=True),
            self.persona.question_prompt(question, None),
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

    @staticmethod
    def _grounded_reaction(data: CheckinData, pred, ctx: UserContext) -> str:
        target_gap = data.sleep_duration - ctx.target_sleep_hours
        sleep_note = (
            "your sleep is below your personal target"
            if target_gap < 0
            else "your sleep meets your personal target"
            if target_gap == 0
            else "your sleep is above your personal target"
        )
        concern = (
            "That gives me a clear reason to take today's predicted risk seriously."
            if pred.label.lower() != "low"
            else "That does not give me a reason to panic, but it is still worth using today gently."
        )
        return (
            f"Here is the honest read on today: {sleep_note}, and your predicted burnout risk is {pred.label.lower()}. "
            f"{concern} I would rather you respond with one realistic adjustment than demand a perfect routine. "
            "Look at the part of today that feels most changeable, then give that area a small amount of care "
            "instead of trying to fix every sleep and study habit at once. "
            "A steadier next step will help you understand what supports you without turning this check-in into a score."
        )

    @staticmethod
    def _grounded_recommendations(data: CheckinData) -> list:
        recs = []
        if data.sleep_duration < 8:
            recs.append("Choose a more sleep-friendly wind-down and protect a calm start to tomorrow.")
        if data.screen_time >= 4:
            recs.append("Create a low-friction screen break so your eyes and attention have a chance to reset.")
        if data.caffeine_intake >= 3:
            recs.append("Make caffeine earlier and simpler so it has less chance of disturbing your evening.")
        if data.study_hours >= 6:
            recs.append("Use a short pause between study blocks and end with a clear stopping point.")
        if not recs:
            recs.append("Keep the routine that supported today's check-in and notice what made it easier.")
        return recs[:3]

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

    # ---------------------------------------------------------------- info
    def knowledge(self) -> ModelKnowledge:
        return self.persona.knowledge

    def status(self) -> dict:
        return {
            "llm": self.llm.status(),
            "voice": {"provider": "fish_audio", "configured": bool(self.voice and self.voice.is_configured())},
            "model_loaded": self.predictor.model_path.exists(),
        }
