"""Run from backend/:  python -m pytest tests -q
No internet, Ollama, Gemini, Fish Audio or database needed: they are replaced with fakes.
Set BURNOUT_MODEL_PATH if burnout_model.pkl is not next to main.py.
"""
import json
import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aura_ai.api import build_router
from aura_ai.companion import MikuCompanion
from aura_ai.config import AISettings
from aura_ai.context import UserContext, affection_tier
from aura_ai.llm.base import LLMError, LLMProvider
from aura_ai.llm.router import HybridLLM
from aura_ai.ml.knowledge import ComparisonReportParser, PersonaKnowledgeBuilder
from aura_ai.ml.predictor import BurnoutPredictor, CheckinData
from aura_ai.persona import MikuPersona
from aura_ai.voice.fish import FishAudioVoice, TTSProvider, VoiceError

FIXTURE = Path(__file__).parent / "fixtures" / "model_comparison.txt"
MODEL = AISettings.from_env().model_path
needs_model = pytest.mark.skipif(not MODEL.exists(), reason="burnout_model.pkl not found")

BAD_DAY = CheckinData(5.0, 8.0, 3.0, 4, 3, 33.0)
GOOD_DAY = CheckinData(8.5, 3.0, 2.0, 1, 9, 29.0)


class FakeLLM(LLMProvider):
    def __init__(self, name, kind, reply=None, fail=False):
        self.name, self.kind, self.reply, self.fail, self.calls = name, kind, reply, fail, 0

    def generate(self, system, prompt, **kw):
        self.calls += 1
        if self.fail:
            raise LLMError(f"{self.name} down")
        return self.reply

    def is_available(self):
        return not self.fail


class FakeVoice(TTSProvider):
    def __init__(self, fail=False):
        self.fail = fail

    def synthesize(self, text):
        if self.fail:
            raise VoiceError("down")
        return b"ID3fake-mp3"

    def is_configured(self):
        return True


class FakeRepo:
    def get(self, user_id):
        return UserContext(name="Alex", affection_points=7, sleep_debt=4.5)


RECS = "- Sleep by 10 PM tonight.\n- Cut coffee to 2 cups.\n- Screens off 30 minutes early."
SPEECH = json.dumps({"thought": "Too little sleep again.", "say": "Hmph. High risk. Sleep early tonight."})


def companion(local, online, voice=None):
    knowledge = ComparisonReportParser().parse(FIXTURE.read_text())
    predictor = BurnoutPredictor(MODEL)
    return MikuCompanion(predictor, MikuPersona(knowledge), HybridLLM(local, online), voice, FakeRepo())


# ---------------------------------------------------------------- knowledge
def test_parser_reads_every_section():
    k = ComparisonReportParser().parse(FIXTURE.read_text())
    assert k.rows == 500 and k.class_counts == {"Low": 91, "Moderate": 255, "High": 154}
    assert k.cv_folds == 5 and len(k.cv_results) == 4
    assert k.cv_results[3]["model"] == "Random Forest (100 trees)" and k.cv_results[3]["f1"] == 0.91
    assert k.best_model == "Random Forest (100 trees)"
    assert k.test_accuracy == 0.85
    assert k.confusion_matrix["High"] == {"Low": 0, "Moderate": 8, "High": 23}
    assert k.test_per_class["Low"]["recall"] == 0.78
    assert list(k.feature_importance)[0] == "Sleep_Duration"
    assert "rules" in " ".join(k.honest_notes)


def test_knowledge_prompt_has_real_numbers_and_limits():
    p = ComparisonReportParser().parse(FIXTURE.read_text()).to_prompt()
    assert "Random Forest" in p and "0.91" in p and "Honest limits" in p


@needs_model
def test_builder_saves_and_reloads(tmp_path):
    b = PersonaKnowledgeBuilder(BurnoutPredictor(MODEL), FIXTURE, tmp_path / "k.json")
    k = b.build()
    assert k.classes == ["Low", "Moderate", "High"] and k.sklearn_version
    assert "Temperature_C" in k.features
    b.save(k)
    assert b.load().cv_results == k.cv_results


# ---------------------------------------------------------------- predictor
@needs_model
def test_predictor_levels_and_explanations():
    p = BurnoutPredictor(MODEL)
    bad, good = p.predict(BAD_DAY), p.predict(GOOD_DAY)
    assert bad.level == 2 and good.level == 0
    assert bad.rule_score == 6 and good.rule_score == 0
    assert abs(sum(bad.probabilities.values()) - 1) < 0.02


@needs_model
def test_out_of_range_inputs_are_flagged():
    pred = BurnoutPredictor(MODEL).predict(CheckinData(2.0, 3.0, 8.0, 1, 5, 30.0))
    assert len(pred.range_warnings) == 2  # sleep 2h and screen 8h were never in the training data


# ---------------------------------------------------------------- hybrid routing
@needs_model
def test_normal_path_uses_ollama_then_gemini():
    ollama, gemini = FakeLLM("ollama", "local", RECS), FakeLLM("gemini", "online", SPEECH)
    r = companion(ollama, gemini).react("u1", BAD_DAY)
    assert r.providers == {"insight": "ollama", "speech": "gemini"} and not r.degraded
    assert len(r.recommendations) == 3 and r.thought and r.say.startswith("Hmph")


@needs_model
def test_gemini_offline_falls_back_to_ollama_for_speech():
    ollama = FakeLLM("ollama", "local", RECS)  # replies in plain text, not JSON
    r = companion(ollama, FakeLLM("gemini", "online", fail=True)).react("u1", BAD_DAY)
    assert r.providers["speech"] == "ollama" and r.degraded and r.say


@needs_model
def test_ollama_offline_falls_back_to_gemini_for_insights():
    gemini = FakeLLM("gemini", "online", SPEECH)
    r = companion(FakeLLM("ollama", "local", fail=True), gemini).react("u1", BAD_DAY)
    assert r.providers["insight"] == "gemini" and r.degraded


@needs_model
def test_everything_offline_still_answers_with_templates():
    r = companion(FakeLLM("ollama", "local", fail=True), FakeLLM("gemini", "online", fail=True)).react("u1", BAD_DAY)
    assert r.providers == {"insight": "template", "speech": "template"}
    assert "high" in r.say.lower() and r.recommendations


@needs_model
def test_voice_attached_and_voice_failure_is_not_fatal():
    ok = companion(FakeLLM("o", "local", RECS), FakeLLM("g", "online", SPEECH), FakeVoice())
    assert ok.react("u1", BAD_DAY, speak=True).audio_base64
    bad = companion(FakeLLM("o", "local", RECS), FakeLLM("g", "online", SPEECH), FakeVoice(fail=True))
    r = bad.react("u1", BAD_DAY, speak=True)
    assert r.audio_base64 is None and r.providers["voice"] == "unavailable" and r.say


# ---------------------------------------------------------------- persona parsing, voice, tiers
def test_persona_parsers_are_tolerant():
    assert MikuPersona.parse_speech('```json\n{"thought":"t","say":"hi"}\n```') == ("t", "hi")
    assert MikuPersona.parse_speech("just plain words") == ("", "just plain words")
    assert MikuPersona.parse_recommendations("1. a\n2) b\n* c\n- d") == ["a", "b", "c"]


def test_fish_text_cleaning_and_config():
    assert FishAudioVoice.clean("**Hi** `there`  #now") == "Hi there now"
    assert not FishAudioVoice("", "").is_configured()
    with pytest.raises(VoiceError):
        FishAudioVoice("", "").synthesize("hello")


def test_affection_tier_matches_main_py():
    assert [affection_tier(p) for p in (0, 4, 5, 14, 15)] == ["cold", "cold", "neutral", "neutral", "warm"]


# ---------------------------------------------------------------- API
@needs_model
def test_api_routes():
    comp = companion(FakeLLM("o", "local", RECS), FakeLLM("g", "online", SPEECH), FakeVoice())
    app = FastAPI()
    app.include_router(build_router(comp, lambda: "u1", lambda: (33.0, True)))
    c = TestClient(app)
    body = {"sleep_duration": 5, "study_hours": 8, "screen_time": 3, "caffeine_intake": 4, "sleep_quality": 3}
    r = c.post("/api/miku/react", json={**body, "speak": True}).json()
    assert r["prediction"]["label"] == "High" and r["audio_base64"] and r["temperature_c"] == 33.0
    assert c.post("/api/miku/ask", json={"question": "which model are you?"}).json()["say"]
    assert c.post("/api/miku/speak", json={"text": "hello"}).content == b"ID3fake-mp3"
    assert c.get("/api/miku/knowledge").json()["best_model"] == "Random Forest (100 trees)"
    assert c.get("/api/miku/status").json()["voice"]["configured"] is True
    assert c.post("/api/miku/react", json={**body, "sleep_quality": 99}).status_code == 422
